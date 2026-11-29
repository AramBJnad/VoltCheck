"""All Gemini calls go through `generate_json`.

- Structured output: every call sends a JSON Schema (`response_json_schema`), so answers that must be a
  checklist part id are constrained to an `enum` of the template's own ids.
- Results are cached in ClickHouse by (stage, model, prompt, schema, image hashes), so re-runs only pay for
  what changed.
- On an error the call is retried once, then repeated with MODEL_FALLBACK.
- Tests only: GEMINI_MOCK=true skips Gemini entirely; callers provide a `mock` function that builds a result.
  config.py refuses GEMINI_MOCK outside pytest, so the app itself always calls Gemini.
"""
from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from typing import Any, Callable, Optional

from ..config import settings
from .. import db

log = logging.getLogger("copilot.gemini")
_client = None
_client_lock = threading.Lock()
_sem = threading.BoundedSemaphore(settings.max_parallel)


class GeminiError(RuntimeError):
    pass


def _get_client():
    global _client
    with _client_lock:
        if _client is None:
            if not settings.gemini_api_key:
                raise GeminiError("GEMINI_API_KEY is not set. Add it to .env and restart.")
            from google import genai
            _client = genai.Client(api_key=settings.gemini_api_key)
        return _client


def _cache_key(stage: str, model: str, system: str, prompt: str, schema: dict, images: list[tuple[bytes, str]]) -> str:
    h = hashlib.sha256()
    for part in (stage, model, system, prompt, json.dumps(schema, sort_keys=True)):
        h.update(part.encode("utf-8"))
        h.update(b"\x00")
    for data, mime in images:
        h.update(hashlib.sha256(data).digest())
        h.update(mime.encode())
    return h.hexdigest()


def _call(model: str, system: str, prompt: str, schema: dict, images: list[tuple[bytes, str]], use_schema: bool) -> Any:
    from google.genai import types
    client = _get_client()
    contents: list = []
    for data, mime in images:
        contents.append(types.Part.from_bytes(data=data, mime_type=mime))
    text = prompt
    if not use_schema:
        text += "\n\nReturn only JSON that matches this JSON Schema:\n" + json.dumps(schema)
    contents.append(text)
    cfg = dict(system_instruction=system, temperature=0, response_mime_type="application/json")
    if use_schema:
        cfg["response_json_schema"] = schema
    resp = client.models.generate_content(model=model, contents=contents, config=types.GenerateContentConfig(**cfg))
    raw = (resp.text or "").strip()
    if not raw:
        raise GeminiError(f"{model} returned an empty response.")
    if raw.startswith("```"):
        raw = raw.strip("`")
        raw = raw[raw.find("{"):] if "{" in raw else raw
    return json.loads(raw)


def generate_json(
    stage: str,
    model: str,
    system: str,
    prompt: str,
    schema: dict,
    images: Optional[list[tuple[bytes, str]]] = None,
    mock: Optional[Callable[[], Any]] = None,
    validate: Optional[Callable[[Any], Any]] = None,
) -> Any:
    """Run one structured call (or its cached / mocked result). `validate` may raise to force a retry."""
    images = images or []
    if settings.mock:
        if mock is None:
            raise GeminiError(f"No mock defined for stage {stage}.")
        out = mock()
        return validate(out) if validate else out

    key = _cache_key(stage, model, system, prompt, schema, images)
    cached = db.cache_get(key)
    if cached is not None:
        return cached

    attempts = [(model, True), (model, True), (model, False)]
    if settings.model_fallback and settings.model_fallback != model:
        attempts.append((settings.model_fallback, True))
    last_exc: Optional[Exception] = None
    for i, (m, use_schema) in enumerate(attempts):
        try:
            with _sem:
                t0 = time.time()
                out = _call(m, system, prompt, schema, images, use_schema)
                log.info("%s via %s in %.1fs", stage, m, time.time() - t0)
            if validate:
                out = validate(out)
            db.cache_put(key, out, stage=stage, model=m)
            return out
        except GeminiError as exc:
            if "GEMINI_API_KEY" in str(exc):
                raise
            last_exc = exc
        except Exception as exc:  # network, quota, invalid JSON, schema rejected, validation
            last_exc = exc
        log.warning("%s attempt %d with %s failed: %s", stage, i + 1, m, last_exc)
        time.sleep(min(2 ** i, 6))
    raise GeminiError(f"{stage} failed: {last_exc}")
