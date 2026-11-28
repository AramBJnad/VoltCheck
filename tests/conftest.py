"""Tests never call Gemini: force the dry run and a throwaway data folder before the app is imported."""
import os
import tempfile

os.environ["GEMINI_MOCK"] = "true"
os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="copilot-test-")
