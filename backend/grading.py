import base64

import anthropic

from claude_client import get_client, extract_json

GRADING_MODEL = "claude-haiku-5-5"


class GradingError(Exception):
    pass


def _build_prompt(answer_key: list[dict]) -> str:
    lines = []
    for item in answer_key:
        choices_text = ", ".join(f"{letter}) {text}" for letter, text in item["choices"].items())
        lines.append(f"{item['number']}. {item['question']} Choices: {choices_text}. Correct answer: {item['answer']}")
    key_text = "\n".join(lines)
    return f"""This is a photo of a student's completed answer sheet for a numbered multiple-choice quiz.
Here is the answer key, in question-number order:

{key_text}

For each question number, read what the student wrote or circled as their answer (A, B, C, or D).
Compare it to the correct answer above. Respond with ONLY a JSON array, no other text and no
markdown code fences, like:
[{{"number": 1, "student_answer": "B", "correct": true}}, {{"number": 2, "student_answer": null, "correct": false}}]
If a question's answer is illegible, blank, or ambiguous, use "student_answer": null and "correct": false."""


def grade_answer_sheet(image_bytes: bytes, media_type: str, answer_key: list[dict]) -> list[dict]:
    """
    answer_key: list of {"number": int, "question": str, "choices": {"A": "...", ...}, "answer": "B"}
    Returns: list of {"number": int, "student_answer": str|None, "correct": bool}
    """
    try:
        client = get_client()
    except RuntimeError as e:
        raise GradingError(str(e))

    image_b64 = base64.b64encode(image_bytes).decode("utf-8")
    prompt = _build_prompt(answer_key)

    try:
        response = client.messages.create(
            model=GRADING_MODEL,
            max_tokens=2000,
            messages=[{
                "role": "user",
                "content": [
                    {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": image_b64}},
                    {"type": "text", "text": prompt},
                ],
            }],
        )
    except anthropic.APIError as e:
        raise GradingError(f"Claude API error while grading: {e}")

    text_block = next((b.text for b in response.content if b.type == "text"), None)
    if text_block is None:
        raise GradingError("Claude did not return a text response for grading.")

    try:
        return extract_json(text_block)
    except ValueError as e:
        raise GradingError(f"Could not parse Claude's grading response as JSON: {e}\nRaw response: {text_block}")
