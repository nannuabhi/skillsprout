# TODO

Deferred features, raised but intentionally not built yet. When one of these ships, move its entry into [CHANGELOG.md](CHANGELOG.md) under `[Unreleased]` and remove it from here.

## 1. Subject/topic filter dropdown

Let the parent choose which subjects to include in a day's set (only Math, only Science, a combo, etc.), rather than always mixing all three.

Touches: the daily-set generation flow in `main.py` (`_generate_daily_set`/`_topic_weights`/`_allocate_counts` would need to restrict to the selected subjects' topics) and the frontend (a dropdown/selector, likely on Today's Questions, persisted somewhere — localStorage or passed as a query param to `/daily-set`).

## 2. Manual "generate another set today" button

Let a parent trigger extra practice sets on the same day, not just the one default daily set.

Architectural wrinkle: `daily_sets.date` currently has a UNIQUE constraint and `_get_or_create_daily_set` always reuses the existing row for a date (in `main.py`) — this feature needs multiple sets per day, so that constraint has to go, replaced with something like a round/sequence number. `/grade` is also keyed purely by date today; with multiple sets per day it'll need to know which round to grade against. Also worth deciding deliberately whether extra voluntary practice sets should feed the adaptive topic-weighting the same way the main daily set does, or be excluded so optional bonus practice doesn't skew what counts as "recent test performance."

## 3. Scale to multiple users (server, hosting, DB)

Right now the app assumes exactly one student and one family, running entirely on one Mac, reachable only on the home LAN while that Mac is awake. Turning this into something other families could use (or even just supporting more than one kid in this household) is a much bigger architectural shift than the other items above, worth thinking through deliberately rather than bolting on:

- **No multi-tenancy at all today.** There's no concept of a "user" or "student" anywhere in the schema — `app_settings` is a single row, `daily_sets`/`results`/`questions` aren't scoped to anyone. Supporting multiple students means adding a `students` (or `users`) table and a foreign key through `daily_sets`, `results`, and `app_settings` (grade becomes per-student, not global). Decide whether the static+generated `questions` bank stays shared across students (content can be reused) while `daily_sets`/`results` become per-student.
- **No auth.** Any device on the LAN can hit any endpoint for "the" student. Multiple real users means login (even something simple like a per-family passcode) and making sure one family can't see another's data.
- **SQLite won't hold up under real concurrent multi-user load.** Fine for one family (see earlier note on DB scaling), but a single-writer-locked file is the wrong choice once there are multiple independent households writing concurrently. Would mean migrating to Postgres (e.g. via SQLAlchemy or similar, since `main.py` currently has zero ORM / raw `sqlite3` throughout).
- **Hosting.** Currently: a Mac, `launchd`, reachable only while the laptop is awake and on the home network (by design, see README/CHANGELOG). Real multi-user access means an always-on host — a small cloud VM or PaaS (Fly.io, Railway, Render, etc.), HTTPS via a real domain, and moving `ANTHROPIC_API_KEY` from a shell profile to the hosting provider's secret/env management.
- **CORS.** The current `allow_origin_regex` is deliberately narrow (localhost/LAN IPs on port 5173 only) — would need to open to whatever production frontend domain(s) replace it, not loosen it generically.
- **Frontend hosting.** `npm run dev` (Vite dev server) isn't meant for production; would need `npm run build` served from a static host/CDN (Vercel, Netlify, Cloudflare Pages) pointed at a separately hosted backend API.
- **Cost.** Claude API usage would scale per active user instead of one family's ~$0.06-0.09/month — worth tracking usage per account and deciding whether/how to cap it if this ever goes beyond personal use.

Not an immediate priority — recorded here so the shape of the problem is written down before it's needed, not figured out under pressure later.
