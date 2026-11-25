# Skill Sprout

Daily practice questions (Math, Science, English) for a 4th grader following
BSD's 4th-grade curriculum. Generates 15-20 questions a day, weighted toward
topics the student has recently struggled with.

## How it works

1. **Today's Questions** shows the day's set, numbered. The student answers
   on paper (not in the app).
2. **Submit Answer Sheet** — a parent photographs the completed sheet and
   uploads it. Claude (vision) reads the answers and grades them against the
   answer key.
3. Each day's grading result feeds back into tomorrow's question selection:
   topics with lower recent accuracy (over the last ~3 graded days) get more
   questions, topics with high accuracy get fewer — down to a floor, so
   mastered topics still come up for review occasionally.

**Questions are generated live** each day via the Claude API (`backend/generation.py`),
using the same topic weighting, so the set is always fresh rather than drawn
from a fixed pool. Generated questions are saved into a growing `questions`
table (alongside the original 88-question starter bank in
`backend/question_bank.py`, seeded once on first run) — so the library only
grows over time. If generation fails or `ANTHROPIC_API_KEY` isn't set, the day
falls back to sampling from whatever's already in that table (starter bank +
anything generated so far), so the app still works without a key — just with
less variety until one is configured.

Both generation and grading use Haiku (cheapest current model) — combined,
roughly $0.06-0.09/month for daily use.

## Setup

**Backend:**
```bash
cd backend
python3 -m venv venv
./venv/bin/pip install -r requirements.txt
export ANTHROPIC_API_KEY=sk-ant-...   # needed for live generation + grading; the app still runs without it (see fallback above)
./venv/bin/uvicorn main:app --reload --port 8010
```

**Frontend:**
```bash
cd frontend
npm install
npm run dev
```
Opens at http://localhost:5173 (backend expected at http://localhost:8010 — see `frontend/src/api.ts`).

## Notes / known limitations (v1)

- Multiple choice only (A-D), by design — far more reliable to grade from a
  photo than handwritten free-response answers.
- No login/multi-student support — this is a single-student, local-first app,
  same spirit as the finance-ledger project.
- Generated questions aren't reviewed by a human before being shown — worth
  spot-checking the `questions` table occasionally, especially early on.
