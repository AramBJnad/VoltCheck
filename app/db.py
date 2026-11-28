"""SQLite storage. One file at DATA_DIR/copilot.db; uploads live next to it under DATA_DIR/visits/<id>/."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Optional

from .config import settings

_lock = threading.RLock()
_conn: Optional[sqlite3.Connection] = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS visits (
  id TEXT PRIMARY KEY, created_at REAL, form TEXT, checklist_type TEXT, template TEXT,
  template_hash TEXT, portal_token TEXT UNIQUE
);
CREATE TABLE IF NOT EXISTS uploads (
  id TEXT PRIMARY KEY, visit_id TEXT, kind TEXT, filename TEXT, path TEXT, sha256 TEXT,
  mime TEXT, meta TEXT, created_at REAL
);
CREATE TABLE IF NOT EXISTS runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, visit_id TEXT, state TEXT, stage TEXT, progress REAL,
  started_at REAL, finished_at REAL, error TEXT, output TEXT
);
CREATE TABLE IF NOT EXISTS edits (
  visit_id TEXT, item_id TEXT, value TEXT, status TEXT, note TEXT, by TEXT, at TEXT, locked INTEGER DEFAULT 0,
  PRIMARY KEY (visit_id, item_id)
);
CREATE TABLE IF NOT EXISTS signatures (
  visit_id TEXT, item_id TEXT, name TEXT, at TEXT, PRIMARY KEY (visit_id, item_id)
);
CREATE TABLE IF NOT EXISTS requests (
  id TEXT PRIMARY KEY, visit_id TEXT, target_key TEXT, item_id TEXT, part_id TEXT, kind TEXT,
  prompt TEXT, options TEXT, status TEXT, answer TEXT, created_at REAL, updated_at REAL
);
CREATE TABLE IF NOT EXISTS llm_cache (
  key TEXT PRIMARY KEY, value TEXT, stage TEXT, model TEXT, created_at REAL
);
"""


def conn() -> sqlite3.Connection:
    global _conn
    with _lock:
        if _conn is None:
            settings.data_dir.mkdir(parents=True, exist_ok=True)
            _conn = sqlite3.connect(settings.data_dir / "copilot.db", check_same_thread=False)
            _conn.row_factory = sqlite3.Row
            _conn.executescript(SCHEMA)
            _conn.commit()
        return _conn


def _exec(sql: str, args: tuple = ()) -> sqlite3.Cursor:
    with _lock:
        cur = conn().execute(sql, args)
        conn().commit()
        return cur


def _rows(sql: str, args: tuple = ()) -> list[dict]:
    with _lock:
        return [dict(r) for r in conn().execute(sql, args).fetchall()]


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def visit_dir(visit_id: str) -> Path:
    p = settings.data_dir / "visits" / visit_id
    p.mkdir(parents=True, exist_ok=True)
    return p


# --- visits ---------------------------------------------------------------------------------
def create_visit(form: dict, checklist_type: str, template: dict, template_hash: str) -> str:
    vid = new_id()
    _exec("INSERT INTO visits VALUES (?,?,?,?,?,?,?)",
          (vid, time.time(), json.dumps(form), checklist_type, json.dumps(template), template_hash, uuid.uuid4().hex))
    return vid


def get_visit(visit_id: str) -> Optional[dict]:
    rows = _rows("SELECT * FROM visits WHERE id=?", (visit_id,))
    if not rows:
        return None
    v = rows[0]
    v["form"] = json.loads(v["form"])
    v["template"] = json.loads(v["template"])
    return v


def visit_by_token(token: str) -> Optional[dict]:
    rows = _rows("SELECT id FROM visits WHERE portal_token=?", (token,))
    return get_visit(rows[0]["id"]) if rows else None


def list_visits() -> list[dict]:
    out = []
    for r in _rows("SELECT id, created_at, form, checklist_type FROM visits ORDER BY created_at DESC"):
        r["form"] = json.loads(r["form"])
        out.append(r)
    return out


# --- uploads --------------------------------------------------------------------------------
def add_upload(visit_id: str, kind: str, filename: str, path: str, sha: str, mime: str, meta: dict) -> str:
    uid = new_id()
    _exec("INSERT INTO uploads VALUES (?,?,?,?,?,?,?,?,?)",
          (uid, visit_id, kind, filename, path, sha, mime, json.dumps(meta), time.time()))
    return uid


def uploads(visit_id: str, kind: Optional[str] = None) -> list[dict]:
    sql = "SELECT * FROM uploads WHERE visit_id=?" + (" AND kind=?" if kind else "") + " ORDER BY created_at"
    rows = _rows(sql, (visit_id, kind) if kind else (visit_id,))
    for r in rows:
        r["meta"] = json.loads(r["meta"] or "{}")
    return rows


def get_upload(upload_id: str) -> Optional[dict]:
    rows = _rows("SELECT * FROM uploads WHERE id=?", (upload_id,))
    if not rows:
        return None
    rows[0]["meta"] = json.loads(rows[0]["meta"] or "{}")
    return rows[0]


# --- runs -----------------------------------------------------------------------------------
def start_run(visit_id: str) -> int:
    cur = _exec("INSERT INTO runs (visit_id, state, stage, progress, started_at) VALUES (?,?,?,?,?)",
                (visit_id, "running", "Starting", 0.0, time.time()))
    return int(cur.lastrowid)


def update_run(run_id: int, **fields: Any) -> None:
    if "output" in fields and not isinstance(fields["output"], str):
        fields["output"] = json.dumps(fields["output"])
    cols = ", ".join(f"{k}=?" for k in fields)
    _exec(f"UPDATE runs SET {cols} WHERE id=?", (*fields.values(), run_id))


def latest_run(visit_id: str, with_output: bool = True, finished_only: bool = False) -> Optional[dict]:
    sql = "SELECT * FROM runs WHERE visit_id=?" + (" AND state='done'" if finished_only else "") + " ORDER BY id DESC LIMIT 1"
    rows = _rows(sql, (visit_id,))
    if not rows:
        return None
    r = rows[0]
    r["output"] = json.loads(r["output"]) if (with_output and r.get("output")) else None
    return r


# --- edits & signatures ---------------------------------------------------------------------
def edits(visit_id: str) -> dict:
    out = {}
    for r in _rows("SELECT * FROM edits WHERE visit_id=?", (visit_id,)):
        r["value"] = json.loads(r["value"]) if r["value"] else None
        r["locked"] = bool(r["locked"])
        out[r["item_id"]] = r
    return out


def put_edit(visit_id: str, item_id: str, value: dict, status: str, note: str, by: str, locked: bool = False) -> None:
    _exec("INSERT OR REPLACE INTO edits VALUES (?,?,?,?,?,?,?,?)",
          (visit_id, item_id, json.dumps(value), status, note, by, time.strftime("%Y-%m-%d %H:%M"), int(locked)))


def delete_edit(visit_id: str, item_id: str) -> None:
    _exec("DELETE FROM edits WHERE visit_id=? AND item_id=?", (visit_id, item_id))


def delete_locked_edits(visit_id: str, item_ids: list[str]) -> None:
    for iid in item_ids:
        _exec("DELETE FROM edits WHERE visit_id=? AND item_id=? AND locked=1", (visit_id, iid))


def signatures(visit_id: str) -> dict:
    return {r["item_id"]: {"name": r["name"], "at": r["at"]} for r in _rows("SELECT * FROM signatures WHERE visit_id=?", (visit_id,))}


def put_signature(visit_id: str, item_id: str, name: str) -> None:
    _exec("INSERT OR REPLACE INTO signatures VALUES (?,?,?,?)", (visit_id, item_id, name, time.strftime("%Y-%m-%d %H:%M")))


def delete_signature(visit_id: str, item_id: str) -> None:
    _exec("DELETE FROM signatures WHERE visit_id=? AND item_id=?", (visit_id, item_id))


# --- homeowner requests ---------------------------------------------------------------------
def requests(visit_id: str) -> list[dict]:
    rows = _rows("SELECT * FROM requests WHERE visit_id=? ORDER BY created_at", (visit_id,))
    for r in rows:
        r["options"] = json.loads(r["options"] or "[]")
        r["answer"] = json.loads(r["answer"]) if r["answer"] else None
    return rows


def get_request(request_id: str) -> Optional[dict]:
    rows = _rows("SELECT * FROM requests WHERE id=?", (request_id,))
    if not rows:
        return None
    r = rows[0]
    r["options"] = json.loads(r["options"] or "[]")
    r["answer"] = json.loads(r["answer"]) if r["answer"] else None
    return r


def add_request(visit_id: str, target_key: str, item_id: str, part_id: Optional[str], kind: str, prompt: str, options: list) -> str:
    rid = new_id()
    now = time.time()
    _exec("INSERT INTO requests VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
          (rid, visit_id, target_key, item_id, part_id, kind, prompt, json.dumps(options), "draft", None, now, now))
    return rid


def update_request(request_id: str, **fields: Any) -> None:
    if "answer" in fields and fields["answer"] is not None and not isinstance(fields["answer"], str):
        fields["answer"] = json.dumps(fields["answer"])
    if "options" in fields and not isinstance(fields["options"], str):
        fields["options"] = json.dumps(fields["options"])
    fields["updated_at"] = time.time()
    cols = ", ".join(f"{k}=?" for k in fields)
    _exec(f"UPDATE requests SET {cols} WHERE id=?", (*fields.values(), request_id))


# --- Gemini response cache ------------------------------------------------------------------
def cache_get(key: str) -> Any:
    rows = _rows("SELECT value FROM llm_cache WHERE key=?", (key,))
    return json.loads(rows[0]["value"]) if rows else None


def cache_put(key: str, value: Any, stage: str, model: str) -> None:
    _exec("INSERT OR REPLACE INTO llm_cache VALUES (?,?,?,?,?)", (key, json.dumps(value), stage, model, time.time()))
