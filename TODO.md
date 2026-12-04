# TODO

Deferred features, raised but intentionally not built yet. When one of these ships, move its entry into [CHANGELOG.md](CHANGELOG.md) under `[Unreleased]` and remove it from here.

## 1. Scale to multiple users (server, hosting, DB)

Right now the app assumes exactly one student and one family, running entirely on one Mac, reachable only on the home LAN while that Mac is awake. Not an immediate priority overall — recorded here so the shape of the problem is written down before it's needed. Broken into child pieces below, roughly ordered by dependency, so individual pieces can be tackled on their own rather than treating this as one big rewrite.

### 1a. Always-on cloud hosting — **Medium**, no dependencies

Move the backend off this Mac to a host that's reachable without the laptop being awake — a small cloud VM or PaaS (Fly.io, Railway, Render, etc.). Doesn't require any of the other pieces below: the current single-family app can be deployed as-is if the host offers a persistent disk/volume for the SQLite file (several of the PaaS options do). Work involved: pick a host, containerize or adapt to its deploy model (likely a Dockerfile), move `ANTHROPIC_API_KEY` from the shell profile to the host's secret/env management, confirm the SQLite file actually persists across deploys/restarts on that host (this is the detail most likely to bite - some hosts have ephemeral filesystems by default). Can be done completely independently of everything else below.

### 1b. A real shared passcode/gate — **Low-Medium**, pairs naturally with 1a

Once the backend is reachable from the open internet (not just the home LAN), having zero auth at all becomes a real exposure, not just a theoretical one - anyone who finds the URL could hit the API, burn Claude credits, or see/change the family's data. Doesn't need full multi-tenancy to matter: a single shared family passcode (one login gate for the whole app, session cookie, nothing per-student) is a small, self-contained step worth doing alongside 1a, before going further. Full per-family accounts (1f below) replace this later if multi-tenancy happens.

### 1c. Production frontend hosting + CORS update — **Low**, depends on 1a

`npm run dev` isn't meant for production. Once the backend has a real hosted URL (1a), build the frontend (`npm run build`) and serve it from a static host/CDN (Vercel, Netlify, Cloudflare Pages), update the hardcoded `API_BASE` derivation (currently `window.location.hostname`-based, assuming frontend and backend share a host) to point at the real backend URL, and narrow `allow_origin_regex` to that real frontend domain instead of the current localhost/LAN-IP pattern.

### 1d. Migrate SQLite to Postgres — **High**, worth doing only once 1e is actually being tackled

A single-writer-locked SQLite file is fine for one family (see the earlier note on DB scaling in the session), but is the wrong choice once multiple independent households write concurrently. Real engineering lift: `main.py` has zero ORM, raw `sqlite3` throughout - every query needs porting (or adopting SQLAlchemy/asyncpg), plus connection pooling and a real migration tool (Alembic or similar) to replace the ad-hoc `ALTER TABLE`/table-rebuild migrations currently hand-rolled in `startup()`. Premature to do this before 1e is actually planned - it's pure complexity with no payoff for a single-family deployment.

### 1e. Multi-tenancy (student/family profiles) — **High**, depends on 1d in practice

There's no concept of a "user" or "student" anywhere in the schema today - `app_settings` is a single row, `daily_sets`/`results`/`questions` aren't scoped to anyone. Needs a `students` (or `families`) table and a foreign key through `daily_sets`, `results`, and `app_settings` (grade/subjects/topics become per-student, not global), plus UI for picking/switching which student's view you're looking at. Open design question to settle deliberately: does the static+generated `questions` bank stay shared across students (content can be reused across families) while only `daily_sets`/`results` become per-student, or does the whole bank get partitioned too?

### 1f. Full per-family auth — **Medium-High**, depends on 1e

Replaces the single shared passcode from 1b with real per-family login, so multiple families can't see each other's data. Needed once 1e exists; not worth building before it.

### 1g. Per-account cost tracking/caps — **Medium**, depends on 1e/1f

Claude API usage would scale per active family instead of one family's ~$0.06-0.09/month. Needs usage logging per account and a mechanism to warn/cap when a family exceeds some budget. Only makes sense once "an account" is a real concept (1e) - no reason to build this earlier.

## 2. Per-topic difficulty level — **Medium**, no dependencies

Right now there's one `grade_level` (1-12) for the whole app, and the bank is already organized per (topic, grade) - e.g. `fractions` questions exist tagged at several grade levels (the bank already has grade 7 content for some topics, generated when those topics were sampled at grade 7). That structure can be reused directly: instead of inventing a separate "easy/medium/hard" tag that would mean backfilling every existing question, add a **per-topic grade override** - a parent can bump one topic (e.g. fractions, if the kid's breezing through it) to sample from a higher grade's pool while every other topic stays at the base `grade_level`, and similarly dial a struggling topic down to an easier grade. Pieces involved:
- Schema: a `topic_grade_overrides` field in `app_settings` (topic -> grade), analogous to the existing `topics` filter - absent/empty means "use the base grade_level," same opt-in-by-default shape as every other settings field so far.
- Sampling: `_bank_pool`/`_fill_from_bank`/`_generate_daily_set` currently take one `grade` for the whole draw - needs to resolve the effective grade per topic from the override map before building each topic's pool.
- Background replenish: `_replenish_topic`/`_schedule_replenish` are already keyed by `(grade, topic)`, so topping up an overridden topic at its overridden grade falls out naturally - no new mechanism needed there.
- UI: likely lives next to each topic in the topic-filter popover (a small per-topic grade stepper) rather than as its own section.
- Open question to settle before building: if a topic's overridden grade has little or no banked content yet, the first few days for that topic lean on live generation until the background top-up catches up (same cold-start behavior every grade/topic already has) - worth confirming that's an acceptable tradeoff rather than pre-seeding.
