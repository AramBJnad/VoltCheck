"""Settings, read once from the environment (.env in the project root)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def _bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, "") or default)
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    gemini_api_key: str
    mock: bool
    model_triage: str
    model_second_look: str
    model_transcript: str
    model_fill: str
    model_compiler: str
    model_requests: str
    model_fallback: str
    model_enhancer: str
    photo_enhancer: str
    second_look: bool
    max_parallel: int
    host: str
    port: int
    public_base_url: str
    data_dir: Path

    @property
    def gemini_ready(self) -> bool:
        return self.mock or bool(self.gemini_api_key)


def load() -> Settings:
    data_dir = Path(os.getenv("DATA_DIR", "data"))
    if not data_dir.is_absolute():
        data_dir = ROOT / data_dir
    host = os.getenv("HOST", "127.0.0.1")
    port = _int("PORT", 8000)
    return Settings(
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        mock=_bool("GEMINI_MOCK", False),
        model_triage=os.getenv("MODEL_TRIAGE", "gemini-4-carbon"),
        model_second_look=os.getenv("MODEL_SECOND_LOOK", "gemini-4-carbon"),
        model_transcript=os.getenv("MODEL_TRANSCRIPT", "gemini-4-argon"),
        model_fill=os.getenv("MODEL_FILL", "gemini-4-argon"),
        model_compiler=os.getenv("MODEL_COMPILER", "gemini-4-carbon"),
        model_requests=os.getenv("MODEL_REQUESTS", "gemini-3.5-flash-lite"),
        model_fallback=os.getenv("MODEL_FALLBACK", "gemini-3.8-flash"),
        model_enhancer=os.getenv("MODEL_ENHANCER", "gemini-3-pro-image"),
        photo_enhancer=(os.getenv("PHOTO_ENHANCER", "gemini").strip().lower() or "gemini"),
        second_look=_bool("SECOND_LOOK", True),
        max_parallel=max(1, _int("MAX_PARALLEL_CALLS", 4)),
        host=host,
        port=port,
        public_base_url=os.getenv("PUBLIC_BASE_URL", f"http://{host}:{port}").rstrip("/"),
        data_dir=data_dir,
    )


settings = load()

# Source files shipped with the challenge (read-only inputs)
TYPES_FILE = ROOT / "checklist.types.ts"
EXAMPLE_TEMPLATE = ROOT / "checklist.example.en.json"
