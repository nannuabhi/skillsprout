# TODO

Deferred features, raised but intentionally not built yet. When one of these ships, move its entry into [CHANGELOG.md](CHANGELOG.md) under `[Unreleased]` and remove it from here.

## 1. Grade-level dropdown

Select 5th/6th/etc. grade (not just 4th), so question generation/difficulty scales as the kid progresses.

Touches: the generation prompt in `backend/generation.py` (curriculum/grade-level framing), and probably the static starter bank's framing in `backend/question_bank.py` (or a parallel bank per grade). The adaptive weighting logic in `main.py` is grade-agnostic and likely doesn't need to change.

## 2. Subject/topic filter dropdown

Let the parent choose which subjects to include in a day's set (only Math, only Science, a combo, etc.), rather than always mixing all three.

Touches: the daily-set generation flow in `main.py` (`_generate_daily_set`/`_topic_weights`/`_allocate_counts` would need to restrict to the selected subjects' topics) and the frontend (a dropdown/selector, likely on Today's Questions, persisted somewhere — localStorage or passed as a query param to `/daily-set`).

## 3. Manual "generate another set today" button

Let a parent trigger extra practice sets on the same day, not just the one default daily set.

Architectural wrinkle: `daily_sets.date` currently has a UNIQUE constraint and `_get_or_create_daily_set` always reuses the existing row for a date (in `main.py`) — this feature needs multiple sets per day, so that constraint has to go, replaced with something like a round/sequence number. `/grade` is also keyed purely by date today; with multiple sets per day it'll need to know which round to grade against. Also worth deciding deliberately whether extra voluntary practice sets should feed the adaptive topic-weighting the same way the main daily set does, or be excluded so optional bonus practice doesn't skew what counts as "recent test performance."

## 4. Multi-file upload for the answer sheet

`POST /grade` currently takes a single `file: UploadFile` and the frontend (`SubmitAnswerSheet.tsx`) only lets a parent pick/submit one file, but a real answer sheet can be multiple pages (multiple photos).

Needs: backend accepting a list of files (e.g. `files: list[UploadFile]`) and either stitching multiple images into one grading call to Claude vision or sending them together in one request's content blocks, frontend file input changed to `multiple` plus a multi-thumbnail preview before submit, and deciding how page order is determined (upload order vs. explicit numbering) so grading maps answers to the right question numbers.
