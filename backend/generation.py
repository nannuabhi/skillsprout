import anthropic

from claude_client import get_client, extract_json

GENERATION_MODEL = "claude-haiku-5-5"


class GenerationError(Exception):
    pass


def _ordinal(n: int) -> str:
    if 10 <= n % 100 <= 20:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def _approx_age(grade: int) -> str:
    low, high = grade + 5, grade + 6
    return f"{low}-{high} year old"


def _build_prompt(topic_counts: list[dict], grade: int) -> str:
    lines = "\n".join(f"- subject: {t['subject']}, topic: {t['topic']}, count: {t['count']}" for t in topic_counts)
    grade_name = _ordinal(grade)
    return f"""You are writing practice questions for a {grade_name} grade student in the Beaverton
School District (Oregon), aligned to standard {grade_name}-grade curriculum: Math (Common Core),
Science (NGSS), and English/ELA.

Generate multiple-choice questions (exactly 4 choices: A, B, C, D, exactly one correct) for these
subject/topic combinations and counts:

{lines}

Make each question clear, unambiguous, and age-appropriate for a {_approx_age(grade)}. Scale the
difficulty, numbers, and vocabulary to a {grade_name} grader specifically (not a generic elementary
level) even where the topic name is shared across grades. Vary the wording, numbers, and scenarios
so the set feels fresh rather than formulaic.

Aim for the harder end of what's grade-appropriate - the level of a real state assessment item
(e.g. the Oregon Statewide Assessment / Smarter Balanced) or an end-of-chapter test question, not a
simplified first-example-in-the-lesson question. A common failure mode is writing a technically
correct but too-easy question for the stated grade (e.g. single-digit long division for 4th grade,
or a fraction question solvable without real computation) - if a question would feel too easy for a
student who's already covered this topic in class, make the numbers larger, add a step, or phrase it
as a word problem requiring the student to first figure out what operation to use.

Respond with ONLY a JSON array, no other text and no markdown code fences, in this exact format:
[{{"subject": "math", "topic": "fractions", "question": "...", "choices": {{"A": "...", "B": "...", "C": "...", "D": "..."}}, "answer": "B"}}]"""


def generate_questions(topic_counts: list[dict], grade: int = 4) -> list[dict]:
    """
    topic_counts: [{"subject": "math", "topic": "fractions", "count": 3}, ...]
    grade: the student's grade level (e.g. 4 for 4th grade), used to scale difficulty/framing.
    Returns: list of {"subject", "topic", "question", "choices": {...}, "answer"}
    Raises GenerationError on any failure (missing key, API error, malformed response) so
    callers can fall back to the static/accumulated question bank.
    """
    total = sum(t["count"] for t in topic_counts)
    if total == 0:
        return []

    try:
        client = get_client()
    except RuntimeError as e:
        raise GenerationError(str(e))

    prompt = _build_prompt(topic_counts, grade)

    try:
        # Streamed rather than a single blocking create() call: a full 18-question
        # batch at max_tokens=8000 takes ~20-35s, and non-streaming requests at
        # that size risk client/proxy timeouts.
        with client.messages.stream(
            model=GENERATION_MODEL,
            max_tokens=8000,
            messages=[{"role": "user", "content": prompt}],
        ) as stream:
            response = stream.get_final_message()
    except anthropic.APIError as e:
        raise GenerationError(f"Claude API error while generating questions: {e}")

    text_block = next((b.text for b in response.content if b.type == "text"), None)
    if text_block is None:
        raise GenerationError("Claude did not return a text response for generation.")

    try:
        questions = extract_json(text_block)
    except ValueError as e:
        raise GenerationError(f"Could not parse Claude's generation response as JSON: {e}\nRaw response: {text_block}")

    for q in questions:
        if not all(k in q for k in ("subject", "topic", "question", "choices", "answer")):
            raise GenerationError(f"Generated question missing required fields: {q}")
        if q["answer"] not in q["choices"]:
            raise GenerationError(f"Generated question's answer key not among its choices: {q}")

    return questions
