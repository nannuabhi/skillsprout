# Changelog

All notable changes to Skill Sprout are tracked here. Format loosely follows [Keep a Changelog](https://keepachangelog.com/).

## [Unreleased]

- Fixed two real bugs found after real use: (1) the answer-sheet file input replaced the whole selection on every change, so picking photos one at a time (not multi-selecting all at once) silently kept only the last one — now accumulates across separate taps. (2) Submitting a backlog answer sheet (e.g. yesterday's, skipped for lack of an API key) silently graded it against *today's* questions, with no way to target a past day. Added `GET /daily-set/pending` (every date+round with a generated set but no graded results yet) so Submit Answer Sheet auto-detects and defaults to whichever day actually needs grading — no extra taps when there's exactly one, a dropdown to pick among them (plus a "Today" fallback for re-grading) when there's a real backlog.
- Fixed a regression from the fix above: resetting the file input's value (to allow re-picking the same file) broke camera-captured photos on mobile specifically — the photo silently never made it into the selection. Removed the reset. Also replaced the native file input's own "No file(s) chosen" label — which only ever reflected the most recent individual pick, not the cumulative total, and was part of what made this confusing to diagnose — with a styled "Choose Photos" / "Add Another Photo" button; the thumbnail previews are now the only indicator of what's selected.
- Fixed a real data-integrity bug, confirmed against the live database: a settings change could silently regenerate a day's main set even after it had already been shown to a parent or printed — "ungraded" was never a safe proxy for "nobody's seen this yet." A day's main set is now immutable the moment it's created; settings changes only ever affect the next set created from then on (today, if none exists yet, otherwise tomorrow).
- Fixed question repeats across the same day's rounds: a bonus/extra round could resample questions already used in the main set (or another bonus round) for that day, since sampling had no awareness of what other rounds already used. New rounds now exclude every question already used elsewhere that same date before sampling.
- Added 11 new Math topics (prime factorization, addition, subtraction, long multiplication, long division, patterns, data reasoning, algebraic reasoning, GCF, LCM, multi-step operations), and merged the existing `geometry`/`measurement_data` topics into one `geometry_measurement` topic.
- Added a topic-level filter within a subject: a "Customize topics ▾" popover next to the subject pills lets a parent restrict to specific topics (e.g. within Math, just GCF and LCM) instead of every topic in the selected subjects. New `GET /topics` endpoint lists every known topic grouped by subject.

## [1.1.0] - 2026-11-25

- Manual extra practice sets: a "+ Extra Set" pill on Today's Questions lets a parent generate additional bonus rounds beyond the one default daily set, using the same adaptive bank-sampling as the main set. `daily_sets` moved from one row per day to one per (date, round); `/daily-set`, `/answer-key`, and `/grade` all take an optional `round` param. Bonus rounds feed the adaptive weighting (more data is better signal), but the "recent performance" window changed from "last N graded sets" to "last N calendar days with graded results" so a single heavy day of bonus practice can't crowd out the actual multi-day trend. Any "Extra N" round can be removed again (a small "×" on its pill, with confirmation) via `DELETE /daily-set` — the main set can't be removed this way. Also fixed a settings-drift bug this surfaced: the Settings bar only fetched its state once on mount, so it could silently show stale pills if the real setting changed elsewhere — it now re-syncs whenever the tab regains focus.
- Mobile answer-sheet upload now shows the full Photos/Files picker instead of jumping straight to the camera (removed the `capture="environment"` attribute that was forcing camera-only on mobile browsers).
- Decoupled generation from serving: daily-set requests (direct, or via a settings change) now only ever sample the existing accumulated question bank and return near-instantly (measured ~22ms, down from 20-35s), redistributing any one topic's shortfall from topics with surplus. Live generation moved entirely into a background task, fired per grade/topic whenever that topic's bank drops low (`MIN_BANK_PER_TOPIC`), so the bank stays ahead of demand without ever blocking a request. Also fixed a page-staleness bug this surfaced: Today's Questions/Answer Key only fetched once on mount, so a settings change elsewhere left an open page showing old content until a manual reload — both now listen for a change event and refetch automatically.
- Subject/topic filter: toggle Math/Science/English on or off (at least one must stay selected) to restrict which subjects a day's set draws from. Grade and subject controls share one `SettingsBar` component and a single settings save cycle.
- Grade-level setting: a Grade dropdown in the header (3rd-8th) scales question generation difficulty/framing (`backend/generation.py`), with the question bank and daily sets now tracked per-grade (`questions.grade`, `daily_sets.grade`). Changing grade mid-day regenerates today's set immediately unless it's already been graded, in which case today's set is left as-is and the new grade applies from tomorrow. Also fixed a latent bug this surfaced: `generation.py`'s `max_tokens` was too low (4000) for a full 18-question batch, silently truncating and failing some generations — raised to 8000.
- Multi-page answer sheet upload: `POST /grade` and the Submit Answer Sheet page now accept several photos at once (one per page, in order), with a thumbnail preview and per-page remove before submitting. Pages are sent together in one grading call to Claude vision so question numbers are read as one continuous sheet.
- Grading results now show the correct answer (and its text) for every question, not just whether the student got it right.
- New **Answer Key** tab/endpoint (`GET /answer-key`) — lets a parent see the day's questions and answers without uploading anything or calling Claude.
- Print button on Today's Questions, with print-friendly CSS (hides nav/buttons when printing).
- Today's Questions auto-refreshes when the tab is left open past midnight (detected via `visibilitychange`, compares local calendar date), instead of showing yesterday's set.
- LAN/mobile access: backend binds to `0.0.0.0`, CORS relaxed via regex to allow private-IP origins, frontend `API_BASE` derived from `window.location.hostname` instead of hardcoded `127.0.0.1`.
- Backend and frontend auto-start on login via macOS `launchd` LaunchAgents, with auto-restart on crash.

## [1.0.0] - 2026-11-24

Initial MVP.

- 15–20 daily practice questions across Math, Science, and English (4th grade BSD curriculum).
- Adaptive difficulty: topics with weaker recent performance (last 2–3 graded days) get weighted more questions.
- Static starter question bank (88 questions) seeded on first run.
- Live question generation via Claude API, with automatic fallback to the static bank on any failure (no key set, API error, malformed response) — so the bank never exhausts and the app degrades gracefully without a key.
- Parent uploads a photo of the completed answer sheet; Claude vision grades it against the day's answer key.
- Performance tracking by date/topic.
