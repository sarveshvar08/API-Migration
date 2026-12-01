"""Single entry point for LLM calls: Gemini first, Groq as fallback.

Rate limits and overloads (429, 503) are retried with exponential backoff
before moving on to the next provider. With the answer cache on, every valid
answer is saved in outputs/.cache keyed by a hash of the prompt, so a demo can
be re-run without network.
"""

import hashlib
import json
import os
import time
from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

from dotenv import load_dotenv
from pydantic import BaseModel, ValidationError

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

DEFAULT_GEMINI_MODEL = "gemini-3.8-flash"
DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"
TIMEOUT_SECONDS = 60
BACKOFF_SECONDS = (1, 3)  # waits before retries 1 and 2 after a rate limit or overload
TRANSIENT_MARKERS = ("429", "503", "rate limit", "ratelimit", "resource_exhausted",
                     "overloaded", "unavailable", "high demand", "too many requests")
KEY_NAMES = ("GEMINI_API_KEY", "GROQ_API_KEY")

T = TypeVar("T", bound=BaseModel)

request_count = 0  # API requests sent by this process, including failed ones
cache_hits = 0  # answers served from the cache instead of an API request
cache_writes = 0
_cache_dir: Path | None = None
_down: set[str] = set()  # providers that ran out of retries in this run: skipped while another works
sleep = time.sleep  # replaced in tests


class LLMError(RuntimeError):
    """Raised when no provider returns a valid answer."""


def has_api_key() -> bool:
    return any(os.getenv(name) for name in KEY_NAMES)


def missing_key_message() -> str:
    return ("No LLM API key found. Add GEMINI_API_KEY or GROQ_API_KEY to .env "
            "(copy .env.example), or run offline with --use-cache after a run that filled the cache.")


def enable_cache(directory: Path) -> None:
    """Serve and save answers in `directory` (one JSON file per prompt hash)."""
    global _cache_dir
    directory.mkdir(parents=True, exist_ok=True)
    _cache_dir = directory


def disable_cache() -> None:
    global _cache_dir
    _cache_dir = None


def _cache_path(full_prompt: str) -> Path | None:
    if _cache_dir is None:
        return None
    return _cache_dir / (hashlib.sha256(full_prompt.encode("utf-8")).hexdigest()[:32] + ".json")


def _is_transient(exc: Exception) -> bool:
    status = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    if status in (429, 500, 502, 503, 504):
        return True
    text = f"{type(exc).__name__} {exc}".lower()
    return any(marker in text for marker in TRANSIENT_MARKERS)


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

    Rate limits and overloads are retried with backoff. Each provider also
    gets one retry that includes the validation error. If it still fails, or
    the API call raises, the next provider is tried.
    """
    full_prompt = (
        f"{prompt}\n\nReply with only a JSON object matching this JSON Schema:\n"
        f"{json.dumps(schema.model_json_schema())}"
    )
    global request_count, cache_hits, cache_writes
    cache_file = _cache_path(full_prompt)
    if cache_file and cache_file.exists():
        try:
            answer = schema.model_validate_json(
                json.loads(cache_file.read_text(encoding="utf-8"))["response"])
            cache_hits += 1
            return answer
        except (ValueError, KeyError, ValidationError, OSError):
            cache_file.unlink(missing_ok=True)  # damaged entry: ask again

    if not has_api_key():
        raise LLMError(missing_key_message())

    errors: list[str] = []
    available = [p for p in PROVIDERS if os.getenv(p[1])]
    healthy = [p for p in available if p[0] not in _down]
    for name, key_name, call in healthy or available:
        api_key = os.getenv(key_name)

        attempt_prompt = full_prompt
        for attempt in (1, 2):
            text = None
            for wait in (*BACKOFF_SECONDS, None):
                request_count += 1
                try:
                    text = call(attempt_prompt, api_key)
                    break
                except Exception as exc:  # network, quota, auth, bad model id
                    errors.append(f"{name}: {type(exc).__name__}: {str(exc)[:200]}")
                    if wait is None or not _is_transient(exc):
                        break
                    print(f"          LLM: {name} busy or rate-limited, retrying in {wait}s", flush=True)
                    sleep(wait)
            if text is None:
                _down.add(name)
                break  # this provider is down: try the next one
            try:
                answer = schema.model_validate_json(text)
            except ValidationError as exc:
                errors.append(f"{name} attempt {attempt}: invalid response: {str(exc)[:300]}")
                attempt_prompt = (
                    f"{full_prompt}\n\nYour previous reply was:\n{text}\n\n"
                    f"It failed validation:\n{exc}\n\nReturn corrected JSON only."
                )
                continue
            _down.discard(name)
            if cache_file:
                cache_file.write_text(json.dumps({"provider": name, "response": text}), encoding="utf-8")
                cache_writes += 1
            return answer

    raise LLMError("All LLM providers failed:\n" + "\n".join(errors))
