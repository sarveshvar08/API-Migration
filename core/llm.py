"""Single entry point for LLM calls: Gemini first, Groq as fallback."""

import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

from dotenv import load_dotenv
from pydantic import BaseModel, ValidationError

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

DEFAULT_GEMINI_MODEL = "gemini-3.8-flash"
DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"
TIMEOUT_SECONDS = 60

T = TypeVar("T", bound=BaseModel)

request_count = 0  # API requests sent by this process, including failed ones


class LLMError(RuntimeError):
    """Raised when no provider returns a valid answer."""


def _call_gemini(prompt: str, api_key: str) -> str:
    from google import genai
    from google.genai import types

    client = genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(timeout=TIMEOUT_SECONDS * 1000),
    )
    response = client.models.generate_content(
        model=os.getenv("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(
            temperature=0,
            response_mime_type="application/json",
        ),
    )
    return response.text or ""


def _call_groq(prompt: str, api_key: str) -> str:
    from groq import Groq

    client = Groq(api_key=api_key, timeout=TIMEOUT_SECONDS)
    response = client.chat.completions.create(
        model=os.getenv("GROQ_MODEL") or DEFAULT_GROQ_MODEL,
        messages=[{"role": "user", "content": prompt}],
        temperature=0,
        response_format={"type": "json_object"},
    )
    return response.choices[0].message.content or ""


PROVIDERS: list[tuple[str, str, Callable[[str, str], str]]] = [
    ("gemini", "GEMINI_API_KEY", _call_gemini),
    ("groq", "GROQ_API_KEY", _call_groq),
]


def call_llm(prompt: str, schema: type[T]) -> T:
    """Ask for JSON matching `schema` and return a validated instance.

    Each provider gets one retry that includes the validation error. If it
    still fails, or the API call raises, the next provider is tried.
    """
    full_prompt = (
        f"{prompt}\n\nReply with only a JSON object matching this JSON Schema:\n"
        f"{json.dumps(schema.model_json_schema())}"
    )
    errors: list[str] = []
    global request_count

    for name, key_name, call in PROVIDERS:
        api_key = os.getenv(key_name)
        if not api_key:
            errors.append(f"{name}: {key_name} not set")
            continue

        attempt_prompt = full_prompt
        for attempt in (1, 2):
            request_count += 1
            try:
                text = call(attempt_prompt, api_key)
            except Exception as exc:  # network, quota, auth, bad model id
                errors.append(f"{name}: {type(exc).__name__}: {exc}")
                break
            try:
                return schema.model_validate_json(text)
            except ValidationError as exc:
                errors.append(f"{name} attempt {attempt}: invalid response: {exc}")
                attempt_prompt = (
                    f"{full_prompt}\n\nYour previous reply was:\n{text}\n\n"
                    f"It failed validation:\n{exc}\n\nReturn corrected JSON only."
                )

    raise LLMError("All LLM providers failed:\n" + "\n".join(errors))
