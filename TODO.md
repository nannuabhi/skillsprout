# TODO

Deferred features, raised but intentionally not built yet. When one of these ships, move its entry into [CHANGELOG.md](CHANGELOG.md) under `[Unreleased]` and remove it from here.

## 1. Topic-level filter within a subject

The existing subject filter (Math/Science/English pills) only narrows at the subject level. A parent might want to drill further within a subject - e.g. within Math, only practice Geometry and Fractions, or only Algebra/LCM/HCF, rather than every Math topic.

Touches:
- **Settings/schema**: `app_settings`/`daily_sets` would need a `topics` field alongside `subjects` (a selected subset of `TOPICS`, defaulting to "all topics within the selected subjects" so it stays backward-compatible with the existing subject-only filter). `_topic_weights` in `main.py` would restrict `allowed_topics` to this subset instead of "every topic whose subject is in `subjects`".
- **Frontend**: a drill-down from the existing subject pills feels like the natural fit (e.g. expand a subject to show its topic checkboxes) rather than a wholly separate control, so topic selection stays scoped to the subjects already chosen.
- **New topics don't exist yet.** The current topic list (`TOPICS` in `question_bank.py`) is 4th-grade-shaped (fractions, geometry, place_value, multiplication_division, measurement_data for Math, etc.) - it has no Algebra/LCM/HCF. Since the grade-level dropdown already scales difficulty per grade, adding higher-grade-appropriate topics raises a real design question worth deciding deliberately rather than guessing: a fixed hardcoded topic list per grade (more predictable, more upfront work to maintain), vs. asking the generation prompt to work from a broader/looser topic concept per grade (more flexible, less precise control over exactly what shows up in the filter UI).

## 2. Scale to multiple users (server, hosting, DB)

Right now the app assumes exactly one student and one family, running entirely on one Mac, reachable only on the home LAN while that Mac is awake. Turning this into something other families could use (or even just supporting more than one kid in this household) is a much bigger architectural shift than the other items above, worth thinking through deliberately rather than bolting on:

- **No multi-tenancy at all today.** There's no concept of a "user" or "student" anywhere in the schema — `app_settings` is a single row, `daily_sets`/`results`/`questions` aren't scoped to anyone. Supporting multiple students means adding a `students` (or `users`) table and a foreign key through `daily_sets`, `results`, and `app_settings` (grade becomes per-student, not global). Decide whether the static+generated `questions` bank stays shared across students (content can be reused) while `daily_sets`/`results` become per-student.
- **No auth.** Any device on the LAN can hit any endpoint for "the" student. Multiple real users means login (even something simple like a per-family passcode) and making sure one family can't see another's data.
- **SQLite won't hold up under real concurrent multi-user load.** Fine for one family (see earlier note on DB scaling), but a single-writer-locked file is the wrong choice once there are multiple independent households writing concurrently. Would mean migrating to Postgres (e.g. via SQLAlchemy or similar, since `main.py` currently has zero ORM / raw `sqlite3` throughout).
- **Hosting.** Currently: a Mac, `launchd`, reachable only while the laptop is awake and on the home network (by design, see README/CHANGELOG). Real multi-user access means an always-on host — a small cloud VM or PaaS (Fly.io, Railway, Render, etc.), HTTPS via a real domain, and moving `ANTHROPIC_API_KEY` from a shell profile to the hosting provider's secret/env management.
- **CORS.** The current `allow_origin_regex` is deliberately narrow (localhost/LAN IPs on port 5173 only) — would need to open to whatever production frontend domain(s) replace it, not loosen it generically.
- **Frontend hosting.** `npm run dev` (Vite dev server) isn't meant for production; would need `npm run build` served from a static host/CDN (Vercel, Netlify, Cloudflare Pages) pointed at a separately hosted backend API.
- **Cost.** Claude API usage would scale per active user instead of one family's ~$0.06-0.09/month — worth tracking usage per account and deciding whether/how to cap it if this ever goes beyond personal use.

Not an immediate priority — recorded here so the shape of the problem is written down before it's needed, not figured out under pressure later.
