import json
import os

import anthropic


def get_client() -> anthropic.Anthropic:
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise RuntimeError(
            "ANTHROPIC_API_KEY is not set. Export it (or add it to your shell profile) "
            "before using a feature that calls the Claude API."
        )
    return anthropic.Anthropic()


def extract_json(text: str):
    """Strips optional markdown code fences and parses the remaining text as JSON."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.startswith("json"):
            cleaned = cleaned[4:]
        cleaned = cleaned.strip()
    return json.loads(cleaned)
