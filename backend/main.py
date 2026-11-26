import json
import random
import sqlite3
from collections import defaultdict
from datetime import date

from fastapi import FastAPI, HTTPException, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware

from question_bank import QUESTIONS, TOPICS, SUBJECTS
from grading import grade_answer_sheet, GradingError
from generation import generate_questions, GenerationError

app = FastAPI(title="Skill Sprout API")

app.add_middleware(
    CORSMiddleware,
    # Matches the Vite dev server on localhost or a LAN IP (so a phone on the
    # same WiFi can reach it too), rather than hardcoding one address that
    # changes if DHCP reassigns it.
    allow_origin_regex=r"http://(localhost|127\.0\.0\.1|192\.168\.\d{1,3}\.\d{1,3}|10\.\d{1,3}\.\d{1,3}\.\d{1,3}):5173",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

DB = "skillsprout.db"
DAILY_SET_SIZE = 18  # within the requested 15-20 range
RECENT_SETS_FOR_WEIGHTING = 3  # "last 2-3 tests"
MIN_TOPIC_WEIGHT = 0.15  # floor so even mastered topics still get reviewed sometimes


def get_db():
    return sqlite3.connect(DB)


@app.on_event("startup")
def startup():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS questions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            subject TEXT NOT NULL,
            topic TEXT NOT NULL,
            question TEXT NOT NULL,
            choices TEXT NOT NULL,
            answer TEXT NOT NULL,
            source TEXT NOT NULL DEFAULT 'generated',
            grade INTEGER NOT NULL DEFAULT 4
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS daily_sets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT UNIQUE NOT NULL,
            question_ids TEXT NOT NULL,
            grade INTEGER NOT NULL DEFAULT 4,
            subjects TEXT NOT NULL DEFAULT '["math","science","english"]'
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS results (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            daily_set_id INTEGER NOT NULL,
            question_id INTEGER NOT NULL,
            subject TEXT NOT NULL,
            topic TEXT NOT NULL,
            student_answer TEXT,
            correct INTEGER NOT NULL,
            FOREIGN KEY(daily_set_id) REFERENCES daily_sets(id)
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS app_settings (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            grade_level INTEGER NOT NULL DEFAULT 4,
            subjects TEXT NOT NULL DEFAULT '["math","science","english"]'
        )
    """)

    # Additive migrations for columns added after the tables already existed
    # on disk (CREATE TABLE IF NOT EXISTS above only helps fresh databases).
    for ddl in (
        "ALTER TABLE questions ADD COLUMN grade INTEGER NOT NULL DEFAULT 4",
        "ALTER TABLE daily_sets ADD COLUMN grade INTEGER NOT NULL DEFAULT 4",
        "ALTER TABLE daily_sets ADD COLUMN subjects TEXT NOT NULL DEFAULT '[\"math\",\"science\",\"english\"]'",
        "ALTER TABLE app_settings ADD COLUMN subjects TEXT NOT NULL DEFAULT '[\"math\",\"science\",\"english\"]'",
    ):
        try:
            cur.execute(ddl)
        except sqlite3.OperationalError:
            pass  # column already exists

    cur.execute("INSERT OR IGNORE INTO app_settings (id, grade_level) VALUES (1, 4)")

    # Seed the static starter bank once. Safe to re-run: only seeds when the
    # table is empty, so questions generated live afterward aren't touched.
    cur.execute("SELECT COUNT(*) FROM questions")
    if cur.fetchone()[0] == 0:
        for q in QUESTIONS:
            cur.execute(
                "INSERT INTO questions (subject, topic, question, choices, answer, source, grade) "
                "VALUES (?, ?, ?, ?, ?, 'static', 4)",
                (q["subject"], q["topic"], q["question"], json.dumps(q["choices"]), q["answer"]),
            )

    conn.commit()
    conn.close()


def _get_grade_level(cur) -> int:
    cur.execute("SELECT grade_level FROM app_settings WHERE id = 1")
    return cur.fetchone()[0]


def _get_subjects(cur) -> list[str]:
    cur.execute("SELECT subjects FROM app_settings WHERE id = 1")
    return json.loads(cur.fetchone()[0])


def _question_by_id(cur, qid: int) -> dict:
    cur.execute("SELECT subject, topic, question, choices, answer FROM questions WHERE id = ?", (qid,))
    subject, topic, question, choices_json, answer = cur.fetchone()
    return {
        "id": qid, "subject": subject, "topic": topic,
        "question": question, "choices": json.loads(choices_json), "answer": answer,
    }


def _recent_topic_accuracy(cur) -> dict:
    """Accuracy per topic across the most recent RECENT_SETS_FOR_WEIGHTING graded
    daily sets. A topic with no results in that window is left out of the dict
    entirely (caller treats that as 'no data yet')."""
    cur.execute("""
        SELECT id FROM daily_sets
        WHERE id IN (SELECT DISTINCT daily_set_id FROM results)
        ORDER BY date DESC LIMIT ?
    """, (RECENT_SETS_FOR_WEIGHTING,))
    recent_set_ids = [row[0] for row in cur.fetchall()]
    if not recent_set_ids:
        return {}

    placeholders = ",".join("?" for _ in recent_set_ids)
    cur.execute(f"""
        SELECT topic, SUM(correct), COUNT(*) FROM results
        WHERE daily_set_id IN ({placeholders})
        GROUP BY topic
    """, recent_set_ids)

    accuracy = {}
    for topic, correct_sum, total in cur.fetchall():
        accuracy[topic] = correct_sum / total
    return accuracy


def _topic_weights(cur, subjects: list[str]) -> dict:
    accuracy = _recent_topic_accuracy(cur)
    allowed_topics = [t for t in TOPICS if _subject_for_topic(t) in subjects]
    raw_weights = {}
    for topic in allowed_topics:
        if topic in accuracy:
            # Lower accuracy -> higher weight (more practice), floored so
            # mastered topics are still sampled occasionally for review.
            raw_weights[topic] = max(1 - accuracy[topic], MIN_TOPIC_WEIGHT)
        else:
            raw_weights[topic] = 0.5  # neutral default until we have data
    total = sum(raw_weights.values())
    return {topic: w / total for topic, w in raw_weights.items()}


def _allocate_counts(weights: dict, total_count: int) -> dict:
    """Largest-remainder rounding so topic allocations sum to exactly total_count."""
    exact = {topic: w * total_count for topic, w in weights.items()}
    base = {topic: int(v) for topic, v in exact.items()}
    remainder = total_count - sum(base.values())
    remainders_sorted = sorted(exact.keys(), key=lambda t: exact[t] - base[t], reverse=True)
    for topic in remainders_sorted[:remainder]:
        base[topic] += 1
    return base


def _subject_for_topic(topic: str) -> str:
    for q in QUESTIONS:
        if q["topic"] == topic:
            return q["subject"]
    return "unknown"


def _sample_from_bank(cur, topic: str, count: int, grade: int) -> list[int]:
    cur.execute("SELECT id FROM questions WHERE topic = ? AND grade = ?", (topic, grade))
    pool = [row[0] for row in cur.fetchall()]
    count = min(count, len(pool))
    return random.sample(pool, count) if count else []


def _generate_daily_set(cur, grade: int, subjects: list[str]) -> list[int]:
    weights = _topic_weights(cur, subjects)
    counts = _allocate_counts(weights, DAILY_SET_SIZE)
    counts = {topic: c for topic, c in counts.items() if c > 0}

    topic_counts_for_prompt = [
        {"subject": _subject_for_topic(topic), "topic": topic, "count": count}
        for topic, count in counts.items()
    ]

    try:
        generated = generate_questions(topic_counts_for_prompt, grade)
    except GenerationError:
        generated = None  # fall back to sampling the accumulated bank below

    selected: list[int] = []
    remaining_counts = dict(counts)

    if generated:
        by_topic = defaultdict(list)
        for q in generated:
            by_topic[q["topic"]].append(q)
        for topic, count in counts.items():
            for q in by_topic.get(topic, [])[:count]:
                cur.execute(
                    "INSERT INTO questions (subject, topic, question, choices, answer, source, grade) "
                    "VALUES (?, ?, ?, ?, ?, 'generated', ?)",
                    (q["subject"], q["topic"], q["question"], json.dumps(q["choices"]), q["answer"], grade),
                )
                selected.append(cur.lastrowid)
                remaining_counts[topic] -= 1

    # Fill any shortfall (generation unavailable/failed, or returned fewer than
    # asked for a topic) from the accumulated bank (static + previously generated)
    # for this grade. Note: the static starter bank is 4th-grade only, so a
    # shortfall at another grade can come back short until enough questions
    # have accumulated for it via live generation.
    for topic, count in remaining_counts.items():
        if count > 0:
            selected.extend(_sample_from_bank(cur, topic, count, grade))

    random.shuffle(selected)
    return selected


def _get_or_create_daily_set(cur, target_date: str) -> tuple[int, list[int], int, list[str]]:
    cur.execute("SELECT id, question_ids, grade, subjects FROM daily_sets WHERE date = ?", (target_date,))
    row = cur.fetchone()
    if row is None:
        grade = _get_grade_level(cur)
        subjects = _get_subjects(cur)
        question_ids = _generate_daily_set(cur, grade, subjects)
        cur.execute(
            "INSERT INTO daily_sets (date, question_ids, grade, subjects) VALUES (?, ?, ?, ?)",
            (target_date, json.dumps(question_ids), grade, json.dumps(subjects)),
        )
        return cur.lastrowid, question_ids, grade, subjects
    daily_set_id, question_ids_json, grade, subjects_json = row
    return daily_set_id, json.loads(question_ids_json), grade, json.loads(subjects_json)


@app.get("/daily-set")
def get_daily_set(for_date: str = None):
    target_date = for_date or date.today().isoformat()
    conn = get_db()
    cur = conn.cursor()

    daily_set_id, question_ids, grade, subjects = _get_or_create_daily_set(cur, target_date)
    conn.commit()

    questions = []
    for i, qid in enumerate(question_ids):
        q = _question_by_id(cur, qid)
        questions.append({
            "number": i + 1,
            "id": qid,
            "subject": q["subject"],
            "topic": q["topic"],
            "question": q["question"],
            "choices": q["choices"],
        })

    conn.close()
    return {"date": target_date, "daily_set_id": daily_set_id, "grade": grade, "subjects": subjects, "questions": questions}


@app.get("/answer-key")
def get_answer_key(for_date: str = None):
    target_date = for_date or date.today().isoformat()
    conn = get_db()
    cur = conn.cursor()

    _, question_ids, grade, subjects = _get_or_create_daily_set(cur, target_date)
    conn.commit()

    questions = []
    for i, qid in enumerate(question_ids):
        q = _question_by_id(cur, qid)
        questions.append({
            "number": i + 1,
            "subject": q["subject"],
            "topic": q["topic"],
            "question": q["question"],
            "choices": q["choices"],
            "answer": q["answer"],
            "answer_text": q["choices"][q["answer"]],
        })

    conn.close()
    return {"date": target_date, "grade": grade, "subjects": subjects, "questions": questions}


@app.get("/settings")
def get_settings():
    conn = get_db()
    cur = conn.cursor()
    grade_level = _get_grade_level(cur)
    subjects = _get_subjects(cur)
    conn.close()
    return {"grade_level": grade_level, "subjects": subjects}


def _apply_settings_to_today(cur, grade_level: int, subjects: list[str]) -> str:
    """Apply newly-saved settings to today's set immediately, not just future
    days: if today's set exists but hasn't been graded yet, regenerate it with
    the new grade/subjects. If it's already been graded, leave it alone so we
    don't wipe today's recorded results."""
    today = date.today().isoformat()
    cur.execute("SELECT id, grade, subjects FROM daily_sets WHERE date = ?", (today,))
    row = cur.fetchone()
    if row is None:
        return "no_set_yet"

    daily_set_id, existing_grade, existing_subjects_json = row
    existing_subjects = json.loads(existing_subjects_json)
    if existing_grade == grade_level and sorted(existing_subjects) == sorted(subjects):
        return "unchanged"

    cur.execute("SELECT COUNT(*) FROM results WHERE daily_set_id = ?", (daily_set_id,))
    already_graded = cur.fetchone()[0] > 0
    if already_graded:
        return "already_graded"

    cur.execute("DELETE FROM daily_sets WHERE id = ?", (daily_set_id,))
    _get_or_create_daily_set(cur, today)
    return "regenerated"


@app.post("/settings")
def update_settings(body: dict):
    grade_level = body.get("grade_level")
    subjects = body.get("subjects")

    if not isinstance(grade_level, int) or not (1 <= grade_level <= 12):
        raise HTTPException(status_code=400, detail="grade_level must be an integer between 1 and 12.")
    if not isinstance(subjects, list) or not subjects or not all(s in SUBJECTS for s in subjects):
        raise HTTPException(status_code=400, detail=f"subjects must be a non-empty list from {SUBJECTS}.")

    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        "UPDATE app_settings SET grade_level = ?, subjects = ? WHERE id = 1",
        (grade_level, json.dumps(subjects)),
    )
    today_status = _apply_settings_to_today(cur, grade_level, subjects)
    conn.commit()
    conn.close()
    return {"grade_level": grade_level, "subjects": subjects, "today_status": today_status}


@app.post("/grade")
async def grade(for_date: str = None, files: list[UploadFile] = File(...)):
    target_date = for_date or date.today().isoformat()
    conn = get_db()
    cur = conn.cursor()

    cur.execute("SELECT id, question_ids FROM daily_sets WHERE date = ?", (target_date,))
    row = cur.fetchone()
    if row is None:
        conn.close()
        raise HTTPException(status_code=404, detail=f"No daily set exists for {target_date} yet.")
    daily_set_id, question_ids_json = row
    question_ids = json.loads(question_ids_json)

    answer_key = []
    for i, qid in enumerate(question_ids):
        q = _question_by_id(cur, qid)
        answer_key.append({
            "number": i + 1,
            "question": q["question"],
            "choices": q["choices"],
            "answer": q["answer"],
        })

    pages = [((await f.read()), f.content_type or "image/jpeg") for f in files]

    try:
        graded = grade_answer_sheet(pages, answer_key)
    except GradingError as e:
        conn.close()
        raise HTTPException(status_code=502, detail=str(e))

    graded_by_number = {item["number"]: item for item in graded}

    cur.execute("DELETE FROM results WHERE daily_set_id = ?", (daily_set_id,))
    results_out = []
    for i, qid in enumerate(question_ids):
        number = i + 1
        q = _question_by_id(cur, qid)
        g = graded_by_number.get(number, {"student_answer": None, "correct": False})
        cur.execute(
            "INSERT INTO results (daily_set_id, question_id, subject, topic, student_answer, correct) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (daily_set_id, qid, q["subject"], q["topic"], g.get("student_answer"), 1 if g.get("correct") else 0),
        )
        results_out.append({
            "number": number,
            "subject": q["subject"],
            "topic": q["topic"],
            "question": q["question"],
            "student_answer": g.get("student_answer"),
            "correct_answer": q["answer"],
            "correct_answer_text": q["choices"][q["answer"]],
            "correct": bool(g.get("correct")),
        })

    conn.commit()
    conn.close()

    total = len(results_out)
    correct = sum(1 for r in results_out if r["correct"])
    return {"date": target_date, "score": f"{correct}/{total}", "results": results_out}


@app.get("/performance")
def performance():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        SELECT ds.date, r.topic, SUM(r.correct), COUNT(*)
        FROM results r
        JOIN daily_sets ds ON ds.id = r.daily_set_id
        GROUP BY ds.date, r.topic
        ORDER BY ds.date DESC
    """)
    rows = cur.fetchall()
    conn.close()
    return [
        {"date": d, "topic": t, "correct": c, "total": total}
        for d, t, c, total in rows
    ]
