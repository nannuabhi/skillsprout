# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

**Keep this file in sync.** The API table and data model below drift from
the real code easily (see finance-ledger's CLAUDE.md for an example of this
having already happened once there). Any time you add/remove/rename a route
in `backend/main.py`, or change `app_settings`/`daily_sets`/`questions`/
`results`'s columns, update the corresponding section below in the same
change.

## What this is

Daily practice questions (Math, Science, English) for one student, generated
live by the Claude API and weighted toward topics they've recently struggled
with. Single-student, local-first in spirit (no multi-tenancy), but — unlike
finance-ledger — now hosted centrally rather than tied to one laptop; see
the `deploy` skill.

## Stack

- **Backend**: FastAPI + SQLite (`backend/main.py`), single-file API, no ORM, raw `sqlite3`. Question generation (`backend/generation.py`) and answer-sheet grading (`backend/grading.py`) both call the Claude API (`backend/claude_client.py`) using `claude-haiku-5-5`.
- **Frontend**: React + TypeScript (Vite) — plain `fetch` calls, no state management library.

## Commands

Install dependencies (once):
```bash
cd backend && python3 -m venv venv && ./venv/bin/pip install -r requirements.txt
npm --prefix frontend install
```

Run the backend:
```bash
cd backend && ./venv/bin/uvicorn main:app --reload --port 8010
```
`ANTHROPIC_API_KEY` must be set in the environment (or `backend/.env`) for
live generation/grading — the app still runs without it, falling back to
sampling from whatever's already in the `questions` table (starter bank +
anything generated so far).

Run the frontend:
```bash
cd frontend && npm run dev
```
Opens at `http://localhost:5173`; expects the backend at `http://localhost:8010` (see `frontend/src/api.ts`).

Frontend build:
```bash
cd frontend && npm run build
```

There are no backend tests yet.

Locally, both processes also auto-start on login via macOS `launchd`
(`~/Library/LaunchAgents/com.skillsprout.backend.plist` and
`com.skillsprout.frontend.plist`), independent of the production deployment
described in the `deploy` skill.

## Architecture

### Backend (`backend/main.py`)

Single-file FastAPI app. CORS is regex-matched against the Vite dev server
on `localhost`/a private LAN IP, port 5173 only (production needs no CORS at
all — see `deploy` skill). Tables (`questions`, `daily_sets`, `results`,
`app_settings`) are created with `CREATE TABLE IF NOT EXISTS` plus a list of
best-effort `ALTER TABLE` statements (swallowing "column already exists") in
`_run_startup()` — there are no real migrations, so schema changes must stay
additive, or be hand-written as one-time, idempotent migrations like the
`daily_sets` `UNIQUE(date, round)` rebuild already there.

Every route takes its connection via the `db_conn` FastAPI dependency
(`Depends(db_conn)`), never `get_db()` directly — its `finally: conn.close()`
is what guarantees the connection (and any write lock it holds) is released
even when a route raises partway through. Connections open in WAL mode with
a 30s busy-timeout, and `check_same_thread=False` (needed because FastAPI's
sync-dependency generator can run its setup and its `finally` teardown on
different threadpool threads for the same request).

Key design points worth knowing before touching generation/sampling logic:

- **A day's set is immutable once created.** `_get_or_create_daily_set`
  creates `(date, round)` once; a settings change afterward never rewrites
  an existing set, only what gets created from then on. "Ungraded" is not a
  safe proxy for "nobody's seen this yet" (a set can be shown or printed
  before being graded).
- **Bank sampling vs. live generation are decoupled.** A request only ever
  samples the existing `questions` bank and returns near-instantly;
  generating new questions happens in a `BackgroundTasks` job, fired per
  `(grade, topic)` whenever that topic's *fresh* (non-reskin, see below)
  count drops below `MIN_BANK_PER_TOPIC`. This means a brand-new grade/topic
  combination (e.g. a just-added per-topic override) can come back short on
  its very first request — the background top-up can't finish before that
  first response goes out. Known, accepted tradeoff.
- **Reskin filtering** (`_is_reskin`) avoids resurfacing a same-scenario,
  reworded-numbers repeat within `RESKIN_LOOKBACK_DAYS`. Replenishment
  triggers off *fresh* (post-filter) counts, not raw bank size — a small
  bank can look "healthy" by raw count while almost all of it is blocked by
  the reskin filter.
- **Per-topic grade overrides** reuse the existing per-`(topic, grade)` bank
  structure (`topic_grade_overrides`, a topic→grade map) rather than a
  separate difficulty tag — sampling, replenishment, and the immutability
  rule all already key off `(grade, topic)`, so an override is just "use a
  different grade for this one topic's share."
- **Adaptive weighting**: topics with lower accuracy over the last
  `RECENT_SETS_FOR_WEIGHTING` *calendar days with any graded results* (all
  rounds that day merged) get sampled more; `MIN_TOPIC_WEIGHT` floors every
  topic so a mastered one still comes up occasionally.

### Frontend (`frontend/src/`)

- `App.tsx` — top-level layout and tab switching.
- `TodaysQuestions.tsx` — the day's question set.
- `AnswerKey.tsx` — parent-only view of questions + correct answers.
- `SubmitAnswerSheet.tsx` — photo upload + grading, defaults to whichever
  day/round actually needs grading via `GET /daily-set/pending`.
- `RoundTabs.tsx` — switch between the main set and any extra practice
  rounds for a day.
- `SettingsBar.tsx` — grade/subjects/topics/answer-mode/per-topic-override
  controls, one shared save cycle.
- `Progress.tsx` — per-topic accuracy view (`GET /performance`).

Each component calls `fetch` against the backend via a shared `API_BASE`
(`src/api.ts`) — `import.meta.env.VITE_API_BASE` if set (production, via
Caddy same-origin reverse proxy — see `deploy` skill), otherwise
`http://${window.location.hostname}:8010` for local/LAN dev. No global store
or router.

## API

| Method | Path                               | Description                                                                 |
|--------|-------------------------------------|------------------------------------------------------------------------------|
| GET    | `/daily-set`                       | Get (creating if needed) a day's question set (`?for_date=&round=`), without answers |
| GET    | `/answer-key`                      | Same set as `/daily-set`, but with correct answers included (parent-only view in the UI) |
| GET    | `/daily-set/pending`               | Every `(date, round)` with a generated set but no graded results yet, oldest first |
| GET    | `/daily-set/rounds`                | List which rounds exist for a date (`?for_date=`)                          |
| POST   | `/daily-set/extra`                 | Generate an additional bonus practice round for a date (`?for_date=`)      |
| DELETE | `/daily-set`                       | Remove a bonus round (`?for_date=&round=`); round 0 (the main set) can't be removed this way |
| GET    | `/topics`                          | Every known topic, grouped by subject                                      |
| GET    | `/settings`                        | Current grade/subjects/topics/answer-mode/per-topic-overrides              |
| POST   | `/settings`                        | Update settings; validates and prunes stale topic/override entries, applies to today's set only if not already created |
| POST   | `/grade`                           | Upload answer-sheet photo(s) (`?for_date=&round=`), grade via Claude vision, save results |
| GET    | `/performance`                     | Per-date, per-topic correct/total counts, across all graded results        |

## Data model

- **questions** — `id`, `subject`, `topic`, `question`, `choices` (JSON array), `answer` (index into `choices`), `source` (`"static"` seed data or `"generated"`), `grade` — the growing question bank; starter bank from `question_bank.py` seeded once on first run, everything else added by live generation
- **daily_sets** — `id`, `date`, `round` (0 = main set, 1+ = bonus rounds; `UNIQUE(date, round)`), `question_ids` (JSON array into `questions`), `grade`, `subjects` (JSON array), `topics` (JSON array or null = no restriction), `answer_mode` (`"multiple_choice"` or `"free_response"`), `topic_grade_overrides` (JSON `{topic: grade}` or null) — every one of these columns is captured at creation time and never changed afterward (see immutability note above)
- **results** — `id`, `daily_set_id`, `question_id`, `subject`, `topic`, `student_answer`, `correct` (bool) — one row per question per graded set; re-grading a set deletes and re-inserts its rows
- **app_settings** — single row (`id = 1`): `grade_level`, `subjects`, `topics`, `answer_mode`, `topic_grade_overrides` — the *current* settings; a day's `daily_sets` row is a snapshot of these at the moment it was created, not a live reference to this table
