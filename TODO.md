# TODO

Deferred features, raised but intentionally not built yet. When one of these ships, move its entry into [CHANGELOG.md](CHANGELOG.md) under `[Unreleased]` and remove it from here.

## 1. Scale to multiple users (DB, multi-tenancy)

Always-on cloud hosting, a shared passcode gate, and production frontend hosting all shipped — see CHANGELOG.md `[Unreleased]`. The app is now reachable at https://skillsprout.pebblestack.us without depending on any laptop being on. What's left here is entirely about supporting *more than one family* (today the app still assumes exactly one student/family). Not an immediate priority — recorded here so the shape of the problem is written down before it's needed. Broken into child pieces below, roughly ordered by dependency.

### 1d. Migrate SQLite to Postgres — **High**, worth doing only once 1e is actually being tackled

A single-writer-locked SQLite file is fine for one family (see the earlier note on DB scaling in the session), but is the wrong choice once multiple independent households write concurrently. Real engineering lift: `main.py` has zero ORM, raw `sqlite3` throughout - every query needs porting (or adopting SQLAlchemy/asyncpg), plus connection pooling and a real migration tool (Alembic or similar) to replace the ad-hoc `ALTER TABLE`/table-rebuild migrations currently hand-rolled in `startup()`. Premature to do this before 1e is actually planned - it's pure complexity with no payoff for a single-family deployment.

### 1e. Multi-tenancy (student/family profiles) — **High**, depends on 1d in practice

There's no concept of a "user" or "student" anywhere in the schema today - `app_settings` is a single row, `daily_sets`/`results`/`questions` aren't scoped to anyone. Needs a `students` (or `families`) table and a foreign key through `daily_sets`, `results`, and `app_settings` (grade/subjects/topics become per-student, not global), plus UI for picking/switching which student's view you're looking at. Open design question to settle deliberately: does the static+generated `questions` bank stay shared across students (content can be reused across families) while only `daily_sets`/`results` become per-student, or does the whole bank get partitioned too?

### 1f. Full per-family auth — **Medium-High**, depends on 1e

Replaces the single shared passcode from 1b with real per-family login, so multiple families can't see each other's data. Needed once 1e exists; not worth building before it.

### 1g. Per-account cost tracking/caps — **Medium**, depends on 1e/1f

Claude API usage would scale per active family instead of one family's ~$0.06-0.09/month. Needs usage logging per account and a mechanism to warn/cap when a family exceeds some budget. Only makes sense once "an account" is a real concept (1e) - no reason to build this earlier.
