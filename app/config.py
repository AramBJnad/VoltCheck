"""Settings, read once from the environment (.env in the project root)."""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def _clean(name: str, default: str = "") -> str:
    raw = os.getenv(name)
    if raw is None:
        return default
    val = raw.split("#", 1)[0].strip()
    return val if val != "" else default


def _bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.split("#", 1)[0].strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        return int(raw.split("#", 1)[0].strip() or default)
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
    model_voice: str
    model_chat: str
    gradium_api_key: str
    gradium_url: str
    gradium_language: str
    gradium_tts_url: str
    gradium_voice: str
    photo_enhancer: str
    second_look: bool
    max_parallel: int
    host: str
    port: int
    public_base_url: str
    data_dir: Path
    clickhouse_url: str
    clickhouse_user: str
    clickhouse_password: str
    clickhouse_database: str
    clickhouse_table_prefix: str

    @property
    def gemini_ready(self) -> bool:
        return self.mock or bool(self.gemini_api_key)


def _mock() -> bool:
    """Dry run (no Gemini calls) exists only for the automated tests. The app itself always uses Gemini."""
    if not _bool("GEMINI_MOCK", False):
        return False
    if "pytest" not in sys.modules:
        raise RuntimeError("GEMINI_MOCK=true is only allowed in the automated tests. "
                           "Remove GEMINI_MOCK from .env (or your environment) and set GEMINI_API_KEY.")
    return True


def load() -> Settings:
    data_dir = Path(_clean("DATA_DIR", "data"))
    if not data_dir.is_absolute():
        data_dir = ROOT / data_dir
    host = _clean("HOST", "127.0.0.1")
    port = _int("PORT", 8000)
    return Settings(
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        mock=_mock(),
        model_triage=_clean("MODEL_TRIAGE", "gemini-4-carbon"),
        model_second_look=_clean("MODEL_SECOND_LOOK", "gemini-4-carbon"),
        model_transcript=_clean("MODEL_TRANSCRIPT", "gemini-4-argon"),
        model_fill=_clean("MODEL_FILL", "gemini-4-argon"),
        model_compiler=_clean("MODEL_COMPILER", "gemini-4-carbon"),
        model_requests=_clean("MODEL_REQUESTS", "gemini-3.5-flash-lite"),
        model_fallback=_clean("MODEL_FALLBACK", "gemini-3.8-flash"),
        model_enhancer=_clean("MODEL_ENHANCER", "gemini-3-pro-image"),
        model_voice=_clean("MODEL_VOICE", "gemini-3.5-transcribe"),
        model_chat=_clean("MODEL_CHAT", "gemini-3.8-flash"),
        gradium_api_key=os.getenv("GRADIUM_API_KEY", "").strip(),
        gradium_url=_clean("GRADIUM_URL", "https://api.gradium.ai/api/speech/asr"),
        gradium_language=_clean("GRADIUM_LANGUAGE", "en").lower(),
        gradium_tts_url=_clean("GRADIUM_TTS_URL", "https://api.gradium.ai/api/speech/tts"),
        gradium_voice=_clean("GRADIUM_VOICE", ""),
        photo_enhancer=(_clean("PHOTO_ENHANCER", "gemini").lower() or "gemini"),
        second_look=_bool("SECOND_LOOK", True),
        max_parallel=max(1, _int("MAX_PARALLEL_CALLS", 4)),
        host=host,
        port=port,
        public_base_url=_clean("PUBLIC_BASE_URL", f"http://{host}:{port}").rstrip("/"),
        data_dir=data_dir,
        clickhouse_url=_clean("CLICKHOUSE_URL", "http://127.0.0.1:8123"),
        clickhouse_user=_clean("CLICKHOUSE_USER", "default"),
        clickhouse_password=os.getenv("CLICKHOUSE_PASSWORD", "").strip(),
        clickhouse_database=_clean("CLICKHOUSE_DATABASE", "onevisit"),
        clickhouse_table_prefix=_clean("CLICKHOUSE_TABLE_PREFIX", ""),
    )


settings = load()

# Source files shipped with the challenge (read-only inputs)
TYPES_FILE = ROOT / "checklist.types.ts"
EXAMPLE_TEMPLATE = ROOT / "checklist.example.en.json"
