import json
import random
import re
import sqlite3
from datetime import date, timedelta
from difflib import SequenceMatcher

from fastapi import Depends, FastAPI, HTTPException, UploadFile, File, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware

from question_bank import QUESTIONS, TOPICS, SUBJECTS, TOPIC_SUBJECTS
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
RECENT_SETS_FOR_WEIGHTING = 3  # "last 2-3 days" with graded results (all rounds merged per day)
MIN_TOPIC_WEIGHT = 0.15  # floor so even mastered topics still get reviewed sometimes
MIN_BANK_PER_TOPIC = 10  # below this, top up that topic/grade in the background
REPLENISH_BATCH_SIZE = 10  # how many questions a background top-up generates at once
RESKIN_LOOKBACK_DAYS = 14  # how far back to avoid resurfacing a reskinned repeat
RESKIN_SKELETON_THRESHOLD = 0.60  # see _is_reskin

# In-process guard so a burst of requests (e.g. rapid settings changes, or
# Today's Questions + Answer Key loading around the same time) doesn't queue
# up duplicate background generations for the same grade/topic.
_replenish_in_progress: set[tuple[int, str]] = set()


def get_db():
    # WAL mode lets readers and writers proceed concurrently instead of
    # blocking on each other; busy_timeout makes a connection retry for a
    # while instead of immediately raising "database is locked" when two
    # writers (e.g. a background replenish commit and a /grade request)
    # land at the same moment. check_same_thread=False: each connection is
    # still only ever used by one request/task at a time, never concurrently
    # from two threads - but FastAPI's sync-dependency generators (db_conn)
    # can run the generator's setup and its `finally` teardown on different
    # threadpool worker threads for the same request, which sqlite3 refuses
    # by default even though nothing is actually concurrent here.
    conn = sqlite3.connect(DB, timeout=30.0, check_same_thread=False)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


def db_conn():
    # A FastAPI dependency instead of each route calling get_db()/conn.close()
    # itself - the `finally` here closes the connection (and releases any
    # write lock it holds) no matter how the route exits, including a raised
    # exception partway through. Routes that called get_db() directly used to
    # skip conn.close() on their error paths, leaking a connection per failed
    # request; those leaked write locks piled up over a long-running session
    # until every request calling _get_or_create_daily_set stalled for the
    # full busy_timeout and the app looked hung ("not loading").
    conn = get_db()
    try:
        yield conn
    finally:
        conn.close()


@app.on_event("startup")
def startup():
    conn = get_db()
    try:
        _run_startup(conn)
    finally:
        conn.close()


def _run_startup(conn):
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
            date TEXT NOT NULL,
            round INTEGER NOT NULL DEFAULT 0,
            question_ids TEXT NOT NULL,
            grade INTEGER NOT NULL DEFAULT 4,
            subjects TEXT NOT NULL DEFAULT '["math","science","english"]',
            topics TEXT,
            UNIQUE(date, round)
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
            subjects TEXT NOT NULL DEFAULT '["math","science","english"]',
            topics TEXT
        )
    """)

    # Additive migrations for columns added after the tables already existed
    # on disk (CREATE TABLE IF NOT EXISTS above only helps fresh databases).
    for ddl in (
        "ALTER TABLE questions ADD COLUMN grade INTEGER NOT NULL DEFAULT 4",
        "ALTER TABLE daily_sets ADD COLUMN grade INTEGER NOT NULL DEFAULT 4",
        "ALTER TABLE daily_sets ADD COLUMN subjects TEXT NOT NULL DEFAULT '[\"math\",\"science\",\"english\"]'",
        "ALTER TABLE app_settings ADD COLUMN subjects TEXT NOT NULL DEFAULT '[\"math\",\"science\",\"english\"]'",
        "ALTER TABLE daily_sets ADD COLUMN topics TEXT",
        "ALTER TABLE app_settings ADD COLUMN topics TEXT",
        "ALTER TABLE daily_sets ADD COLUMN answer_mode TEXT NOT NULL DEFAULT 'multiple_choice'",
        "ALTER TABLE app_settings ADD COLUMN answer_mode TEXT NOT NULL DEFAULT 'multiple_choice'",
        "ALTER TABLE daily_sets ADD COLUMN topic_grade_overrides TEXT",
        "ALTER TABLE app_settings ADD COLUMN topic_grade_overrides TEXT",
    ):
        try:
            cur.execute(ddl)
        except sqlite3.OperationalError:
            pass  # column already exists

    # One-time migration: daily_sets used to have a bare UNIQUE(date) - one set
    # per day, period. Supporting extra practice rounds needs multiple rows
    # per date, so the constraint has to become UNIQUE(date, round). SQLite
    # can't ALTER a table's constraints in place, so this detects the old
    # shape (no `round` column) and rebuilds the table - run after the
    # ADD COLUMN migrations above so grade/subjects are already present on the
    # old table whichever state it was in. Existing rows become round 0
    # (today's normal set).
    cur.execute("PRAGMA table_info(daily_sets)")
    daily_sets_columns = [row[1] for row in cur.fetchall()]
    if "round" not in daily_sets_columns:
        cur.execute("ALTER TABLE daily_sets RENAME TO daily_sets_old")
        cur.execute("""
            CREATE TABLE daily_sets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                date TEXT NOT NULL,
                round INTEGER NOT NULL DEFAULT 0,
                question_ids TEXT NOT NULL,
                grade INTEGER NOT NULL DEFAULT 4,
                subjects TEXT NOT NULL DEFAULT '["math","science","english"]',
                topics TEXT,
                UNIQUE(date, round)
            )
        """)
        cur.execute("""
            INSERT INTO daily_sets (id, date, round, question_ids, grade, subjects)
            SELECT id, date, 0, question_ids, grade, subjects FROM daily_sets_old
        """)
        cur.execute("DROP TABLE daily_sets_old")

    # One-time migration: geometry and measurement_data were merged into a
    # single geometry_measurement topic. Idempotent - a no-op once the rename
    # has happened, since there are no more rows with the old topic names.
    for table in ("questions", "results"):
        cur.execute(
            f"UPDATE {table} SET topic = 'geometry_measurement' WHERE topic IN ('geometry', 'measurement_data')"
        )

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


def _get_grade_level(cur) -> int:
    cur.execute("SELECT grade_level FROM app_settings WHERE id = 1")
    return cur.fetchone()[0]


def _get_subjects(cur) -> list[str]:
    cur.execute("SELECT subjects FROM app_settings WHERE id = 1")
    return json.loads(cur.fetchone()[0])


def _get_answer_mode(cur) -> str:
    cur.execute("SELECT answer_mode FROM app_settings WHERE id = 1")
    return cur.fetchone()[0]


def _get_topics(cur) -> list[str] | None:
    """None means no topic-level restriction - every topic within the
    selected subjects is allowed (the default, backward-compatible with the
    subject-only filter)."""
    cur.execute("SELECT topics FROM app_settings WHERE id = 1")
    raw = cur.fetchone()[0]
    return json.loads(raw) if raw else None


def _get_topic_grade_overrides(cur) -> dict[str, int] | None:
    """topic -> grade, for topics sampled at a different grade than the base
    grade_level (e.g. bump a topic the kid's breezing through, or dial one
    down). None/absent means no topic uses an override - same opt-in-by-
    default shape as `topics`."""
    cur.execute("SELECT topic_grade_overrides FROM app_settings WHERE id = 1")
    raw = cur.fetchone()[0]
    return json.loads(raw) if raw else None


def _question_by_id(cur, qid: int) -> dict:
    cur.execute("SELECT subject, topic, question, choices, answer FROM questions WHERE id = ?", (qid,))
    subject, topic, question, choices_json, answer = cur.fetchone()
    return {
        "id": qid, "subject": subject, "topic": topic,
        "question": question, "choices": json.loads(choices_json), "answer": answer,
    }


def _recent_topic_accuracy(cur) -> dict:
    """Accuracy per topic across the most recent RECENT_SETS_FOR_WEIGHTING
    *calendar days* that have any graded results - merging every round from
    the same day (the main set and any bonus practice rounds) into one day's
    data, so a single day with extra practice rounds can't crowd out the last
    few actual days of trend. A topic with no results in that window is left
    out of the dict entirely (caller treats that as 'no data yet')."""
    cur.execute("""
        SELECT DISTINCT ds.date FROM daily_sets ds
        WHERE ds.id IN (SELECT DISTINCT daily_set_id FROM results)
        ORDER BY ds.date DESC LIMIT ?
    """, (RECENT_SETS_FOR_WEIGHTING,))
    recent_dates = [row[0] for row in cur.fetchall()]
    if not recent_dates:
        return {}

    placeholders = ",".join("?" for _ in recent_dates)
    cur.execute(f"""
        SELECT r.topic, SUM(r.correct), COUNT(*)
        FROM results r
        JOIN daily_sets ds ON ds.id = r.daily_set_id
        WHERE ds.date IN ({placeholders})
        GROUP BY r.topic
    """, recent_dates)

    accuracy = {}
    for topic, correct_sum, total in cur.fetchall():
        accuracy[topic] = correct_sum / total
    return accuracy


def _topic_weights(cur, subjects: list[str], topics: list[str] | None) -> dict:
    accuracy = _recent_topic_accuracy(cur)
    allowed_topics = [
        t for t in TOPICS
        if _subject_for_topic(t) in subjects and (not topics or t in topics)
    ]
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
    return TOPIC_SUBJECTS.get(topic, "unknown")


_NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)?")


def _skeleton(question: str) -> str:
    """Normalize a question for structural comparison: numbers collapsed to
    a single placeholder so wording can be compared independent of which
    specific numbers appear."""
    text = _NUMBER_RE.sub("#", question.lower())
    text = re.sub(r"[^\w\s#]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def _answer_text(choices_json: str, answer: str) -> str:
    return json.loads(choices_json)[answer].strip().lower()


def _is_reskin(q1: str, a1: str, q2: str, a2: str) -> bool:
    """True when two questions look like the same fact/scenario wearing a
    different name or wording - not just the same template reused with
    different numbers (that's fine; it's normal practice variety, and is
    explicitly NOT what this flags). Requires:
    - the correct answer to match (different inputs almost always produce
      a different answer), and
    - if either question contains numbers, those numeric tokens must match
      too (so two problems that coincidentally land on the same answer from
      genuinely different inputs - e.g. two different median-of-a-list
      problems - aren't mistaken for a repeat), and
    - a high text-skeleton similarity, so the sentence itself reads as the
      same question, not just a thematically related one.
    This is a heuristic, not true understanding - it can occasionally flag
    two genuinely different questions that happen to share both an answer
    and most of their wording (e.g. "how many sides does a hexagon have"
    vs "how many lines of symmetry does a hexagon have", which are
    unrelated facts that both happen to equal 6). That kind of rare false
    positive just makes sampling a little more conservative about variety;
    it doesn't merge or hide any actual question."""
    if a1 != a2:
        return False
    n1, n2 = _NUMBER_RE.findall(q1), _NUMBER_RE.findall(q2)
    if (n1 or n2) and n1 != n2:
        return False
    return SequenceMatcher(None, _skeleton(q1), _skeleton(q2)).ratio() >= RESKIN_SKELETON_THRESHOLD


def _recently_used_questions(cur, before_date: str, days: int = RESKIN_LOOKBACK_DAYS) -> list[tuple[str, str]]:
    """(question, answer_text) pairs used in any daily set in the `days`
    before `before_date`, so a new draw can avoid reskinning them even
    though they're not literally the same question id."""
    cutoff = (date.fromisoformat(before_date) - timedelta(days=days)).isoformat()
    cur.execute("SELECT question_ids FROM daily_sets WHERE date >= ? AND date < ?", (cutoff, before_date))
    ids = {qid for (ids_json,) in cur.fetchall() for qid in json.loads(ids_json)}
    if not ids:
        return []
    placeholders = ",".join("?" * len(ids))
    cur.execute(f"SELECT question, choices, answer FROM questions WHERE id IN ({placeholders})", list(ids))
    return [(question, _answer_text(choices, answer)) for question, choices, answer in cur.fetchall()]


def _bank_pool(cur, topic: str, grade: int) -> dict[int, tuple[str, str]]:
    # The bank has accumulated some exact-text duplicates from past live
    # generations (the LLM occasionally regenerates a question it already
    # wrote). Collapse those to one id per unique question text so sampling
    # never offers what looks like the same question twice, without
    # deleting the extra rows (old daily_sets/question_ids may still
    # reference them). Returns id -> (question, answer_text) so callers can
    # also run reskin comparisons without a second query per candidate.
    cur.execute("SELECT id, question, choices, answer FROM questions WHERE topic = ? AND grade = ? ORDER BY id", (topic, grade))
    seen_text = set()
    pool: dict[int, tuple[str, str]] = {}
    for qid, question, choices, answer in cur.fetchall():
        if question in seen_text:
            continue
        seen_text.add(question)
        pool[qid] = (question, _answer_text(choices, answer))
    return pool


def _fill_from_bank(
    cur, counts: dict, topic_grades: dict[str, int], exclude_ids: set[int] = frozenset(), avoid: list[tuple[str, str]] = ()
) -> tuple[list[int], dict]:
    """Sample as close to `counts` (topic -> desired count) as possible, purely
    from the existing bank - no live API call. `topic_grades` resolves each
    topic to the grade its pool should be drawn from (the base grade_level,
    or a per-topic override). `exclude_ids` is skipped entirely (e.g.
    questions already used in another round the same day, so a bonus round
    doesn't repeat what the main set just asked). `avoid` is a list of
    (question, answer_text) pairs - e.g. from recent days - that a pick must
    not be a reskin of; picks made during this same draw are added to that
    avoid-list too, so two reskins of each other can't both land in the same
    set. If a topic is short, the gap is made up from any other topic in
    `counts` that has leftover supply (at that other topic's own grade), so
    the total still gets as close to sum(counts) as the bank currently
    allows. Returns (selected_ids, fresh_counts) where fresh_counts is each
    topic's available (non-excluded, non-reskin-of-something-recent) count
    *before* this draw, used by the caller to decide what needs a background
    top-up."""
    pools = {topic: {qid: qa for qid, qa in _bank_pool(cur, topic, topic_grades[topic]).items() if qid not in exclude_ids}
             for topic in counts}

    avoid_list = list(avoid)

    def blocked(question: str, answer: str) -> bool:
        return any(_is_reskin(question, answer, other_q, other_a) for other_q, other_a in avoid_list)

    # Raw bank size looks "healthy" even when nearly the whole bank is a
    # reskin of something used in the last RESKIN_LOOKBACK_DAYS days - for a
    # small bank that gets reused daily, that's most of it within two weeks.
    # Counting only what's actually still fresh (not blocked against today's
    # avoid list) is what should decide whether to schedule a background
    # top-up; using the raw size here meant replenishment never fired and a
    # requested set could come back far short of DAILY_SET_SIZE with no
    # top-up ever queued to fix it.
    fresh_counts = {
        topic: sum(1 for question, answer in pool.values() if not blocked(question, answer))
        for topic, pool in pools.items()
    }

    selected: list[int] = []
    needed = dict(counts)
    for topic, pool in pools.items():
        ids = list(pool.keys())
        random.shuffle(ids)
        take = needed[topic]
        chosen: list[int] = []
        for qid in ids:
            if len(chosen) >= take:
                break
            question, answer = pool[qid]
            if blocked(question, answer):
                continue
            chosen.append(qid)
            avoid_list.append((question, answer))
            del pool[qid]
        selected.extend(chosen)
        needed[topic] -= len(chosen)

    shortfall = sum(needed.values())
    if shortfall > 0:
        leftover = [(qid, qa) for pool in pools.values() for qid, qa in pool.items()]
        random.shuffle(leftover)
        for qid, (question, answer) in leftover:
            if shortfall <= 0:
                break
            if blocked(question, answer):
                continue
            selected.append(qid)
            avoid_list.append((question, answer))
            shortfall -= 1

    return selected, fresh_counts


def _replenish_topic(grade: int, topic: str):
    """Generate a top-up batch for one grade/topic and add it to the bank.
    Runs as a FastAPI background task, after the response has already been
    sent - never blocks a user-facing request. Uses its own DB connection
    since the request's connection is already closed by the time this runs."""
    key = (grade, topic)
    try:
        subject = _subject_for_topic(topic)
        try:
            generated = generate_questions(
                [{"subject": subject, "topic": topic, "count": REPLENISH_BATCH_SIZE}], grade
            )
        except GenerationError:
            return  # bank just stays as-is; this is best-effort, not user-facing

        conn = get_db()
        try:
            cur = conn.cursor()
            cur.execute("SELECT question, choices, answer FROM questions WHERE topic = ? AND grade = ?", (topic, grade))
            existing = [(question, _answer_text(choices, answer)) for question, choices, answer in cur.fetchall()]
            existing_text = {q for q, _ in existing}
            for q in generated:
                question = q["question"]
                if question in existing_text:
                    continue  # LLM regenerated a question already in the bank - skip it
                answer_text = q["choices"][q["answer"]].strip().lower()
                if any(_is_reskin(question, answer_text, other_q, other_a) for other_q, other_a in existing):
                    continue  # LLM regenerated the same fact/scenario with a cosmetic reword - skip it
                existing_text.add(question)
                existing.append((question, answer_text))
                cur.execute(
                    "INSERT INTO questions (subject, topic, question, choices, answer, source, grade) "
                    "VALUES (?, ?, ?, ?, ?, 'generated', ?)",
                    (q["subject"], q["topic"], q["question"], json.dumps(q["choices"]), q["answer"], grade),
                )
            conn.commit()
        finally:
            conn.close()
    finally:
        _replenish_in_progress.discard(key)


def _schedule_replenish(background_tasks: BackgroundTasks, grade: int, topic: str):
    key = (grade, topic)
    if key in _replenish_in_progress:
        return
    _replenish_in_progress.add(key)
    background_tasks.add_task(_replenish_topic, grade, topic)


def _generate_daily_set(
    cur, grade: int, subjects: list[str], background_tasks: BackgroundTasks,
    exclude_ids: set[int] = frozenset(), topics: list[str] | None = None, target_date: str | None = None,
    topic_grade_overrides: dict[str, int] | None = None,
) -> list[int]:
    weights = _topic_weights(cur, subjects, topics)
    counts = _allocate_counts(weights, DAILY_SET_SIZE)
    counts = {topic: c for topic, c in counts.items() if c > 0}

    # Each topic draws from its own grade's pool - the base grade_level,
    # unless this topic has a per-topic override (e.g. bumped up because the
    # kid's breezing through it, or dialed down for one that's a struggle).
    topic_grades = {topic: (topic_grade_overrides or {}).get(topic, grade) for topic in counts}

    # Avoid reskinning (same scenario/numbers, reworded) anything used in the
    # last couple weeks, not just the exact exclude_ids from other rounds
    # today - see _is_reskin.
    avoid = _recently_used_questions(cur, target_date) if target_date else []

    # Always serve instantly from the existing bank (static + previously
    # generated questions) - no live API call in this request path. The static
    # starter bank is 4th-grade only, so a cold grade/topic can come back with
    # fewer than DAILY_SET_SIZE until its bank has grown enough.
    selected, fresh_counts = _fill_from_bank(cur, counts, topic_grades, exclude_ids, avoid)
    random.shuffle(selected)

    # Keep each used topic's bank topped up in the background so today's
    # shortfall (if any) is less likely next time, and the bank stays ahead of
    # demand generally. Never blocks this request.
    for topic, fresh_count in fresh_counts.items():
        if fresh_count < MIN_BANK_PER_TOPIC:
            _schedule_replenish(background_tasks, topic_grades[topic], topic)

    return selected


def _get_or_create_daily_set(cur, target_date: str, background_tasks: BackgroundTasks, round: int = 0) -> tuple[int, list[int], int, list[str], list[str] | None, str, dict[str, int] | None]:
    cur.execute("SELECT id, question_ids, grade, subjects, topics, answer_mode, topic_grade_overrides FROM daily_sets WHERE date = ? AND round = ?", (target_date, round))
    row = cur.fetchone()
    if row is None:
        grade = _get_grade_level(cur)
        subjects = _get_subjects(cur)
        topics = _get_topics(cur)
        answer_mode = _get_answer_mode(cur)
        topic_grade_overrides = _get_topic_grade_overrides(cur)
        # Exclude questions already used in any other round for this same
        # date, so a bonus round (or the main set, if a bonus round somehow
        # exists first) doesn't repeat what the student just answered.
        cur.execute("SELECT question_ids FROM daily_sets WHERE date = ? AND round != ?", (target_date, round))
        exclude_ids = {qid for (ids_json,) in cur.fetchall() for qid in json.loads(ids_json)}
        question_ids = _generate_daily_set(cur, grade, subjects, background_tasks, exclude_ids, topics, target_date, topic_grade_overrides)
        cur.execute(
            "INSERT INTO daily_sets (date, round, question_ids, grade, subjects, topics, answer_mode, topic_grade_overrides) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (target_date, round, json.dumps(question_ids), grade, json.dumps(subjects), json.dumps(topics) if topics else None, answer_mode, json.dumps(topic_grade_overrides) if topic_grade_overrides else None),
        )
        return cur.lastrowid, question_ids, grade, subjects, topics, answer_mode, topic_grade_overrides
    daily_set_id, question_ids_json, grade, subjects_json, topics_json, answer_mode, topic_grade_overrides_json = row
    return (
        daily_set_id, json.loads(question_ids_json), grade, json.loads(subjects_json),
        (json.loads(topics_json) if topics_json else None), answer_mode,
        (json.loads(topic_grade_overrides_json) if topic_grade_overrides_json else None),
    )


def _next_round(cur, target_date: str) -> int:
    cur.execute("SELECT COALESCE(MAX(round), -1) FROM daily_sets WHERE date = ?", (target_date,))
    return cur.fetchone()[0] + 1


@app.get("/daily-set")
def get_daily_set(background_tasks: BackgroundTasks, for_date: str = None, round: int = 0, conn=Depends(db_conn)):
    target_date = for_date or date.today().isoformat()
    cur = conn.cursor()

    daily_set_id, question_ids, grade, subjects, topics, answer_mode, topic_grade_overrides = _get_or_create_daily_set(cur, target_date, background_tasks, round)
    conn.commit()

    questions = []
    for i, qid in enumerate(question_ids):
        q = _question_by_id(cur, qid)
        question = {
            "number": i + 1,
            "id": qid,
            "subject": q["subject"],
            "topic": q["topic"],
            "question": q["question"],
        }
        if answer_mode != "free_response":
            question["choices"] = q["choices"]
        questions.append(question)

    return {"date": target_date, "round": round, "daily_set_id": daily_set_id, "grade": grade, "subjects": subjects, "topics": topics, "answer_mode": answer_mode, "topic_grade_overrides": topic_grade_overrides, "questions": questions}


@app.get("/answer-key")
def get_answer_key(background_tasks: BackgroundTasks, for_date: str = None, round: int = 0, conn=Depends(db_conn)):
    target_date = for_date or date.today().isoformat()
    cur = conn.cursor()

    _, question_ids, grade, subjects, topics, answer_mode, topic_grade_overrides = _get_or_create_daily_set(cur, target_date, background_tasks, round)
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

    return {"date": target_date, "round": round, "grade": grade, "subjects": subjects, "topics": topics, "answer_mode": answer_mode, "topic_grade_overrides": topic_grade_overrides, "questions": questions}


@app.get("/daily-set/pending")
def get_pending_sets(conn=Depends(db_conn)):
    """Every (date, round) that has a generated set but no graded results yet,
    oldest first - lets Submit Answer Sheet default to whichever day actually
    needs grading instead of always assuming 'today' (which silently grades
    the wrong day if yesterday's sheet never got submitted)."""
    cur = conn.cursor()
    cur.execute("""
        SELECT date, round FROM daily_sets
        WHERE id NOT IN (SELECT DISTINCT daily_set_id FROM results)
        ORDER BY date ASC, round ASC
    """)
    pending = [{"date": d, "round": r} for d, r in cur.fetchall()]
    return {"pending": pending}


@app.get("/daily-set/rounds")
def get_rounds(for_date: str = None, conn=Depends(db_conn)):
    target_date = for_date or date.today().isoformat()
    cur = conn.cursor()
    cur.execute("SELECT round FROM daily_sets WHERE date = ? ORDER BY round", (target_date,))
    rounds = [row[0] for row in cur.fetchall()]
    return {"date": target_date, "rounds": rounds}


@app.post("/daily-set/extra")
def create_extra_set(background_tasks: BackgroundTasks, for_date: str = None, conn=Depends(db_conn)):
    """Manually generate an additional practice round for a date (beyond the
    one default daily set), e.g. for a parent who wants to give the kid more
    practice on a given day. Uses the same adaptive bank-sampling as the main
    set - bonus rounds are full-strength practice, not a special reduced mode."""
    target_date = for_date or date.today().isoformat()
    cur = conn.cursor()

    next_round = _next_round(cur, target_date)
    daily_set_id, question_ids, grade, subjects, topics, answer_mode, topic_grade_overrides = _get_or_create_daily_set(cur, target_date, background_tasks, next_round)
    conn.commit()

    questions = []
    for i, qid in enumerate(question_ids):
        q = _question_by_id(cur, qid)
        question = {
            "number": i + 1,
            "id": qid,
            "subject": q["subject"],
            "topic": q["topic"],
            "question": q["question"],
        }
        if answer_mode != "free_response":
            question["choices"] = q["choices"]
        questions.append(question)

    return {"date": target_date, "round": next_round, "daily_set_id": daily_set_id, "grade": grade, "subjects": subjects, "topics": topics, "answer_mode": answer_mode, "topic_grade_overrides": topic_grade_overrides, "questions": questions}


@app.delete("/daily-set")
def delete_round(for_date: str = None, round: int = None, conn=Depends(db_conn)):
    """Remove a bonus round a parent decides they don't want after all
    (e.g. created just to try the feature). The main set (round 0) can't be
    deleted this way - it's always the baseline for the day."""
    if round is None or round == 0:
        raise HTTPException(status_code=400, detail="Only bonus rounds (round > 0) can be removed, not the main set.")

    target_date = for_date or date.today().isoformat()
    cur = conn.cursor()

    cur.execute("SELECT id FROM daily_sets WHERE date = ? AND round = ?", (target_date, round))
    row = cur.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail=f"No set exists for {target_date} round {round}.")

    daily_set_id = row[0]
    cur.execute("DELETE FROM results WHERE daily_set_id = ?", (daily_set_id,))
    cur.execute("DELETE FROM daily_sets WHERE id = ?", (daily_set_id,))
    conn.commit()
    return {"date": target_date, "round": round, "deleted": True}


@app.get("/topics")
def get_topics():
    """Every topic the app knows about, grouped by subject - lets the
    frontend build the topic-filter UI without hardcoding the topic list,
    which would drift out of sync as topics are added."""
    by_subject: dict[str, list[str]] = {s: [] for s in SUBJECTS}
    for topic in TOPICS:
        by_subject[_subject_for_topic(topic)].append(topic)
    return by_subject


@app.get("/settings")
def get_settings(conn=Depends(db_conn)):
    cur = conn.cursor()
    grade_level = _get_grade_level(cur)
    subjects = _get_subjects(cur)
    topics = _get_topics(cur)
    answer_mode = _get_answer_mode(cur)
    topic_grade_overrides = _get_topic_grade_overrides(cur)
    return {"grade_level": grade_level, "subjects": subjects, "topics": topics, "answer_mode": answer_mode, "topic_grade_overrides": topic_grade_overrides}


def _apply_settings_to_today(
    cur, grade_level: int, subjects: list[str], topics: list[str] | None, answer_mode: str,
    topic_grade_overrides: dict[str, int] | None,
) -> str:
    """New settings take effect the moment a day's main set (round 0) is first
    created - whatever grade/subjects/topics are current at that moment, via
    _get_or_create_daily_set. They do NOT retroactively change a set that
    already exists for today, graded or not: once a set exists, a parent may
    already have viewed or printed it, and a kid may already be answering it
    on paper - there's no way to tell from "ungraded" alone whether that's
    true, and overwriting it out from under them silently regenerates
    different questions than whatever is on the physical sheet, with no way
    to recover which questions were originally on it (this happened for
    real: a subject-filter change replaced an already-printed day's set).
    So: an existing set is simply immutable from here on, same as bonus
    rounds already were."""
    today = date.today().isoformat()
    cur.execute("SELECT id, grade, subjects, topics, answer_mode, topic_grade_overrides FROM daily_sets WHERE date = ? AND round = 0", (today,))
    row = cur.fetchone()
    if row is None:
        return "no_set_yet"

    _, existing_grade, existing_subjects_json, existing_topics_json, existing_answer_mode, existing_overrides_json = row
    existing_subjects = json.loads(existing_subjects_json)
    existing_topics = json.loads(existing_topics_json) if existing_topics_json else None
    existing_overrides = json.loads(existing_overrides_json) if existing_overrides_json else None
    if (
        existing_grade == grade_level
        and sorted(existing_subjects) == sorted(subjects)
        and sorted(existing_topics or []) == sorted(topics or [])
        and existing_answer_mode == answer_mode
        and (existing_overrides or {}) == (topic_grade_overrides or {})
    ):
        return "unchanged"

    return "locked"


ANSWER_MODES = ("multiple_choice", "free_response")


@app.post("/settings")
def update_settings(body: dict, conn=Depends(db_conn)):
    grade_level = body.get("grade_level")
    subjects = body.get("subjects")
    topics = body.get("topics")
    answer_mode = body.get("answer_mode", "multiple_choice")
    topic_grade_overrides = body.get("topic_grade_overrides")

    if not isinstance(grade_level, int) or not (1 <= grade_level <= 12):
        raise HTTPException(status_code=400, detail="grade_level must be an integer between 1 and 12.")
    if not isinstance(subjects, list) or not subjects or not all(s in SUBJECTS for s in subjects):
        raise HTTPException(status_code=400, detail=f"subjects must be a non-empty list from {SUBJECTS}.")
    if topics is not None:
        if not isinstance(topics, list) or not all(isinstance(t, str) and t in TOPICS for t in topics):
            raise HTTPException(status_code=400, detail="topics must be a list of valid topic keys, or null.")
        # Drop any topic that doesn't belong to one of the selected subjects
        # (e.g. a subject was deselected after the topic was picked). If
        # nothing's left, that just means "no topic restriction" - same as
        # not filtering by topic at all, not an error.
        topics = [t for t in topics if _subject_for_topic(t) in subjects] or None
    if answer_mode not in ANSWER_MODES:
        raise HTTPException(status_code=400, detail=f"answer_mode must be one of {ANSWER_MODES}.")
    if topic_grade_overrides is not None:
        if (
            not isinstance(topic_grade_overrides, dict)
            or not all(isinstance(t, str) and t in TOPICS for t in topic_grade_overrides)
            or not all(isinstance(g, int) and 1 <= g <= 12 for g in topic_grade_overrides.values())
        ):
            raise HTTPException(status_code=400, detail="topic_grade_overrides must be a map of valid topic keys to an integer grade between 1 and 12, or null.")
        # Drop any override for a topic that's no longer in the active
        # topic/subject selection, and any override that's a no-op (equal to
        # the base grade) - same "absent means no restriction" shape as
        # `topics`. If nothing's left, that's the same as no overrides.
        relevant_topics = topics if topics is not None else [t for t in TOPICS if _subject_for_topic(t) in subjects]
        topic_grade_overrides = {
            t: g for t, g in topic_grade_overrides.items() if t in relevant_topics and g != grade_level
        } or None

    cur = conn.cursor()
    cur.execute(
        "UPDATE app_settings SET grade_level = ?, subjects = ?, topics = ?, answer_mode = ?, topic_grade_overrides = ? WHERE id = 1",
        (grade_level, json.dumps(subjects), json.dumps(topics) if topics else None, answer_mode, json.dumps(topic_grade_overrides) if topic_grade_overrides else None),
    )
    today_status = _apply_settings_to_today(cur, grade_level, subjects, topics, answer_mode, topic_grade_overrides)
    conn.commit()
    return {"grade_level": grade_level, "subjects": subjects, "topics": topics, "answer_mode": answer_mode, "topic_grade_overrides": topic_grade_overrides, "today_status": today_status}


@app.post("/grade")
async def grade(for_date: str = None, round: int = 0, files: list[UploadFile] = File(...), conn=Depends(db_conn)):
    target_date = for_date or date.today().isoformat()
    cur = conn.cursor()

    cur.execute("SELECT id, question_ids, answer_mode FROM daily_sets WHERE date = ? AND round = ?", (target_date, round))
    row = cur.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail=f"No daily set exists for {target_date} (round {round}) yet.")
    daily_set_id, question_ids_json, answer_mode = row
    question_ids = json.loads(question_ids_json)

    answer_key = []
    for i, qid in enumerate(question_ids):
        q = _question_by_id(cur, qid)
        answer_key.append({
            "number": i + 1,
            "question": q["question"],
            "choices": q["choices"],
            "answer": q["answer"],
            "answer_text": q["choices"][q["answer"]],
        })

    pages = [((await f.read()), f.content_type or "image/jpeg") for f in files]

    # Any uncaught exception here becomes a bare 500 that skips the CORS
    # middleware, so the browser only reports "Load failed" - turn every
    # failure into an HTTPException so the real reason reaches the UI.
    try:
        graded = grade_answer_sheet(pages, answer_key, answer_mode)
        graded_by_number = {int(item["number"]): item for item in graded}
    except GradingError as e:
        raise HTTPException(status_code=502, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Grading crashed: {type(e).__name__}: {e}")

    try:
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
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Saving results failed: {type(e).__name__}: {e}")

    total = len(results_out)
    correct = sum(1 for r in results_out if r["correct"])
    return {"date": target_date, "round": round, "score": f"{correct}/{total}", "results": results_out}


@app.get("/performance")
def performance(conn=Depends(db_conn)):
    cur = conn.cursor()
    cur.execute("""
        SELECT ds.date, r.topic, SUM(r.correct), COUNT(*)
        FROM results r
        JOIN daily_sets ds ON ds.id = r.daily_set_id
        GROUP BY ds.date, r.topic
        ORDER BY ds.date DESC
    """)
    rows = cur.fetchall()
    return [
        {"date": d, "topic": t, "correct": c, "total": total}
        for d, t, c, total in rows
    ]
