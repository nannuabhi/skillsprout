import base64

import anthropic

from claude_client import get_client, extract_json

GRADING_MODEL = "claude-haiku-5-5"


class GradingError(Exception):
    pass


def _build_prompt_multiple_choice(answer_key: list[dict]) -> str:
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


def _build_prompt_free_response(answer_key: list[dict]) -> str:
    lines = [f"{item['number']}. {item['question']} Correct answer: {item['answer_text']}" for item in answer_key]
    key_text = "\n".join(lines)
    return f"""This is a photo of a student's completed answer sheet for a numbered quiz with no
multiple-choice options - the student had to write their own answer for each question, not
circle one. Here is the answer key, in question-number order:

{key_text}

For each question number, read what the student wrote as their answer. Judge it correct if it
matches the correct answer's value or meaning, even if formatted or worded differently (e.g.
"3000" vs "3,000" vs "3000 cm" when the unit is implied by the question, an equivalent fraction,
or a reasonable paraphrase of a short written answer). Respond with ONLY a JSON array, no other
text and no markdown code fences, like:
[{{"number": 1, "student_answer": "12 cm", "correct": true}}, {{"number": 2, "student_answer": null, "correct": false}}]
"student_answer" should be exactly what the student wrote, as text. If a question's answer is
illegible or blank, use "student_answer": null and "correct": false."""


def grade_answer_sheet(pages: list[tuple[bytes, str]], answer_key: list[dict], answer_mode: str = "multiple_choice") -> list[dict]:
    """
    pages: list of (image_bytes, media_type), in page order (page 1 first).
    answer_key: list of {"number": int, "question": str, "choices": {"A": "...", ...},
        "answer": "B", "answer_text": "..."}
    answer_mode: "multiple_choice" (student circles a letter) or "free_response"
        (student writes their own answer, no choices were shown).
    Returns: list of {"number": int, "student_answer": str|None, "correct": bool}
    """
    try:
        client = get_client()
    except RuntimeError as e:
        raise GradingError(str(e))

    prompt = (
        _build_prompt_free_response(answer_key)
        if answer_mode == "free_response"
        else _build_prompt_multiple_choice(answer_key)
    )
    if len(pages) > 1:
        prompt = (
            f"The student's answer sheet spans {len(pages)} pages, attached in order (page 1 first). "
            "Read question numbers across all pages as one continuous sheet.\n\n" + prompt
        )

    image_blocks = [
        {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": base64.b64encode(image_bytes).decode("utf-8")}}
        for image_bytes, media_type in pages
    ]

    try:
        response = client.messages.create(
            model=GRADING_MODEL,
            max_tokens=2000,
            messages=[{
                "role": "user",
                "content": [
                    *image_blocks,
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
