"""Tests never call Gemini: load .env for ClickHouse credentials, force dry-run, temp DATA_DIR, and isolated test tables."""
import atexit
import os
import shutil
import tempfile
from pathlib import Path
from uuid import uuid4

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

_TEST_PREFIX = f"test_{uuid4().hex[:8]}_"
_TEST_DATA_DIR = tempfile.mkdtemp(prefix="copilot-test-")

os.environ["GEMINI_MOCK"] = "true"
os.environ["DATA_DIR"] = _TEST_DATA_DIR
os.environ["CLICKHOUSE_TABLE_PREFIX"] = _TEST_PREFIX

_cleaned = False


def _cleanup() -> None:
    global _cleaned
    if _cleaned:
        return
    _cleaned = True
    try:
        from app import db

        if _TEST_PREFIX.startswith("test_"):
            db.drop_prefixed_tables(_TEST_PREFIX)
    finally:
        shutil.rmtree(_TEST_DATA_DIR, ignore_errors=True)


def pytest_sessionfinish(session, exitstatus) -> None:
    _cleanup()


atexit.register(_cleanup)
