"""ClickHouse storage. Tables live in CLICKHOUSE_DATABASE; uploads live on disk under DATA_DIR/visits/<id>/."""
from __future__ import annotations

import json
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

import clickhouse_connect
from clickhouse_connect.driver.client import Client

from .config import settings

TABLES: tuple[str, ...] = (
    "visits",
    "uploads",
    "runs",
    "edits",
    "signatures",
    "requests",
    "llm_cache",
)

_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_lock = threading.RLock()
_ver_lock = threading.Lock()
_tls = threading.local()
_bootstrapped = False
_next_run_id = 0
_last_version = 0

_RUN_COLS: tuple[str, ...] = (
    "id",
    "visit_id",
    "state",
    "stage",
    "progress",
    "started_at",
    "finished_at",
    "error",
    "output",
)
_EDIT_COLS: tuple[str, ...] = (
    "visit_id",
    "item_id",
    "value",
    "status",
    "note",
    "by",
    "at",
    "locked",
    "is_deleted",
    "version",
)
_SIGNATURE_COLS: tuple[str, ...] = (
    "visit_id",
    "item_id",
    "name",
    "at",
    "is_deleted",
    "version",
)
_REQUEST_COLS: tuple[str, ...] = (
    "id",
    "visit_id",
    "target_key",
    "item_id",
    "part_id",
    "kind",
    "prompt",
    "options",
    "status",
    "answer",
    "created_at",
    "updated_at",
)


def _ident(name: str) -> str:
    if not _IDENT_RE.match(name):
        raise ValueError(f"Invalid ClickHouse identifier: {name!r}")
    return name


def _table_name(base: str) -> str:
    return _ident(f"{settings.clickhouse_table_prefix}{base}")


def _qtable(base: str) -> str:
    return f"`{_table_name(base)}`"


def _parse_url(raw_url: str) -> tuple[str, int, bool]:
    cleaned = (raw_url or "http://127.0.0.1:8123").split("#", 1)[0].strip()
    if not cleaned:
        cleaned = "http://127.0.0.1:8123"
    if "://" not in cleaned:
        cleaned = f"http://{cleaned}"
    parsed = urlparse(cleaned)
    scheme = (parsed.scheme or "http").lower()
    if scheme not in ("http", "https"):
        raise ValueError(f"Unsupported CLICKHOUSE_URL scheme: {scheme!r}")
    secure = scheme == "https"
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or (8443 if secure else 8123)
    return host, port, secure


def _new_client(database: str) -> Client:
    host, port, secure = _parse_url(settings.clickhouse_url)
    return clickhouse_connect.get_client(
        host=host,
        port=port,
        username=settings.clickhouse_user,
        password=settings.clickhouse_password,
        database=_ident(database),
        secure=secure,
        autogenerate_session_id=False,
    )


def _schema_ddls() -> list[str]:
    return [
        f"""
        CREATE TABLE IF NOT EXISTS {_qtable('visits')} (
            `id` String,
            `created_at` Float64,
            `form` String,
            `checklist_type` String,
            `template` String,
            `template_hash` String,
            `portal_token` String
        ) ENGINE = MergeTree()
        ORDER BY (`created_at`, `id`)
        """,
        f"""
        CREATE TABLE IF NOT EXISTS {_qtable('uploads')} (
            `id` String,
            `visit_id` String,
            `kind` String,
            `filename` String,
            `path` String,
            `sha256` String,
            `mime` String,
            `meta` String,
            `created_at` Float64
        ) ENGINE = MergeTree()
        ORDER BY (`visit_id`, `created_at`, `id`)
        """,
        f"""
        CREATE TABLE IF NOT EXISTS {_qtable('runs')} (
            `id` Int64,
            `visit_id` String,
            `state` String,
            `stage` String,
            `progress` Float64,
            `started_at` Float64,
            `finished_at` Nullable(Float64),
            `error` Nullable(String),
            `output` Nullable(String),
            `version` UInt64
        ) ENGINE = ReplacingMergeTree(`version`)
        ORDER BY `id`
        """,
        f"""
        CREATE TABLE IF NOT EXISTS {_qtable('edits')} (
            `visit_id` String,
            `item_id` String,
            `value` Nullable(String),
            `status` String,
            `note` String,
            `by` String,
            `at` String,
            `locked` UInt8,
            `is_deleted` UInt8,
            `version` UInt64
        ) ENGINE = ReplacingMergeTree(`version`)
        ORDER BY (`visit_id`, `item_id`)
        """,
        f"""
        CREATE TABLE IF NOT EXISTS {_qtable('signatures')} (
            `visit_id` String,
            `item_id` String,
            `name` String,
            `at` String,
            `is_deleted` UInt8,
            `version` UInt64
        ) ENGINE = ReplacingMergeTree(`version`)
        ORDER BY (`visit_id`, `item_id`)
        """,
        f"""
        CREATE TABLE IF NOT EXISTS {_qtable('requests')} (
            `id` String,
            `visit_id` String,
            `target_key` String,
            `item_id` String,
            `part_id` Nullable(String),
            `kind` String,
            `prompt` String,
            `options` String,
            `status` String,
            `answer` Nullable(String),
            `created_at` Float64,
            `updated_at` Float64,
            `version` UInt64
        ) ENGINE = ReplacingMergeTree(`version`)
        ORDER BY `id`
        """,
        f"""
        CREATE TABLE IF NOT EXISTS {_qtable('llm_cache')} (
            `key` String,
            `value` String,
            `stage` String,
            `model` String,
            `created_at` Float64,
            `version` UInt64
        ) ENGINE = ReplacingMergeTree(`version`)
        ORDER BY `key`
        """,
    ]


def _ensure_bootstrapped() -> None:
    global _bootstrapped, _next_run_id
    if _bootstrapped:
        return
    with _lock:
        if _bootstrapped:
            return
        db_name = _ident(settings.clickhouse_database)
        boot = _new_client("default")
        try:
            boot.command(f"CREATE DATABASE IF NOT EXISTS `{db_name}`")
        finally:
            boot.close()

        client = _new_client(db_name)
        for ddl in _schema_ddls():
            client.command(ddl)

        res = client.query(f"SELECT coalesce(max(`id`), 0) FROM {_qtable('runs')}")
        _next_run_id = int(res.result_rows[0][0] or 0) if res.result_rows else 0
        _tls.client = client
        _bootstrapped = True


def _client() -> Client:
    _ensure_bootstrapped()
    client = getattr(_tls, "client", None)
    if client is None:
        client = _new_client(settings.clickhouse_database)
        _tls.client = client
    return client


def _next_version() -> int:
    global _last_version
    with _ver_lock:
        now_ns = time.time_ns()
        if now_ns <= _last_version:
            _last_version += 1
        else:
            _last_version = now_ns
        return _last_version


def _insert(base: str, rows: list[list[Any]], columns: list[str]) -> None:
    _client().insert(_table_name(base), rows, column_names=columns)


def _rows(sql: str, params: Optional[dict[str, Any]] = None) -> list[dict[str, Any]]:
    res = _client().query(sql, parameters=params or {})
    return [dict(r) for r in res.named_results()]


def ping() -> bool:
    _client().command("SELECT 1")
    return True


def drop_prefixed_tables(prefix: Optional[str] = None) -> None:
    pfx = settings.clickhouse_table_prefix if prefix is None else prefix
    if not pfx:
        raise ValueError("Refusing to drop unprefixed ClickHouse tables.")
    db_name = _ident(settings.clickhouse_database)
    client = _new_client(db_name)
    try:
        for base in TABLES:
            tbl = _ident(f"{pfx}{base}")
            client.command(f"DROP TABLE IF EXISTS `{tbl}`")
    finally:
        client.close()


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def visit_dir(visit_id: str) -> Path:
    p = settings.data_dir / "visits" / visit_id
    p.mkdir(parents=True, exist_ok=True)
    return p


# --- visits ---------------------------------------------------------------------------------
def create_visit(form: dict, checklist_type: str, template: dict, template_hash: str) -> str:
    vid = new_id()
    _insert(
        "visits",
        [[vid, time.time(), json.dumps(form), checklist_type, json.dumps(template), template_hash, uuid.uuid4().hex]],
        ["id", "created_at", "form", "checklist_type", "template", "template_hash", "portal_token"],
    )
    return vid


def get_visit(visit_id: str) -> Optional[dict]:
    rows = _rows(
        f"SELECT `id`, `created_at`, `form`, `checklist_type`, `template`, `template_hash`, `portal_token` "
        f"FROM {_qtable('visits')} WHERE `id` = {{visit_id:String}} LIMIT 1",
        {"visit_id": visit_id},
    )
    if not rows:
        return None
    v = rows[0]
    v["form"] = json.loads(v["form"])
    v["template"] = json.loads(v["template"])
    return v


def visit_by_token(token: str) -> Optional[dict]:
    rows = _rows(
        f"SELECT `id` FROM {_qtable('visits')} WHERE `portal_token` = {{token:String}} LIMIT 1",
        {"token": token},
    )
    return get_visit(rows[0]["id"]) if rows else None


def list_visits() -> list[dict]:
    out = []
    for r in _rows(
        f"SELECT `id`, `created_at`, `form`, `checklist_type` FROM {_qtable('visits')} ORDER BY `created_at` DESC"
    ):
        r["form"] = json.loads(r["form"])
        out.append(r)
    return out


# --- uploads --------------------------------------------------------------------------------
def add_upload(visit_id: str, kind: str, filename: str, path: str, sha: str, mime: str, meta: dict) -> str:
    uid = new_id()
    _insert(
        "uploads",
        [[uid, visit_id, kind, filename, path, sha, mime, json.dumps(meta), time.time()]],
        ["id", "visit_id", "kind", "filename", "path", "sha256", "mime", "meta", "created_at"],
    )
    return uid


def uploads(visit_id: str, kind: Optional[str] = None) -> list[dict]:
    where = "`visit_id` = {visit_id:String}" + (" AND `kind` = {kind:String}" if kind else "")
    params: dict[str, Any] = {"visit_id": visit_id}
    if kind:
        params["kind"] = kind
    rows = _rows(
        f"SELECT `id`, `visit_id`, `kind`, `filename`, `path`, `sha256`, `mime`, `meta`, `created_at` "
        f"FROM {_qtable('uploads')} WHERE {where} ORDER BY `created_at`, `id`",
        params,
    )
    for r in rows:
        r["meta"] = json.loads(r["meta"] or "{}")
    return rows


def get_upload(upload_id: str) -> Optional[dict]:
    rows = _rows(
        f"SELECT `id`, `visit_id`, `kind`, `filename`, `path`, `sha256`, `mime`, `meta`, `created_at` "
        f"FROM {_qtable('uploads')} WHERE `id` = {{upload_id:String}} LIMIT 1",
        {"upload_id": upload_id},
    )
    if not rows:
        return None
    rows[0]["meta"] = json.loads(rows[0]["meta"] or "{}")
    return rows[0]


# --- runs -----------------------------------------------------------------------------------
def start_run(visit_id: str) -> int:
    global _next_run_id
    with _lock:
        _ensure_bootstrapped()
        _next_run_id += 1
        run_id = _next_run_id
        _insert(
            "runs",
            [[run_id, visit_id, "running", "Starting", 0.0, time.time(), None, None, None, _next_version()]],
            [*_RUN_COLS, "version"],
        )
        return int(run_id)


def update_run(run_id: int, **fields: Any) -> None:
    if not fields:
        return
    if "output" in fields and fields["output"] is not None and not isinstance(fields["output"], str):
        fields["output"] = json.dumps(fields["output"])
    with _lock:
        rows = _rows(
            f"SELECT `id`, `visit_id`, `state`, `stage`, `progress`, `started_at`, `finished_at`, `error`, `output` "
            f"FROM {_qtable('runs')} FINAL WHERE `id` = {{run_id:Int64}} LIMIT 1",
            {"run_id": int(run_id)},
        )
        if not rows:
            return
        row = rows[0]
        for k, val in fields.items():
            if k not in _RUN_COLS:
                raise ValueError(f"Unknown run field: {k!r}")
            row[k] = val
        _insert(
            "runs",
            [[*(row[c] for c in _RUN_COLS), _next_version()]],
            [*_RUN_COLS, "version"],
        )


def latest_run(visit_id: str, with_output: bool = True, finished_only: bool = False) -> Optional[dict]:
    out_col = "`output`" if with_output else "CAST(NULL AS Nullable(String)) AS `output`"
    where = "`visit_id` = {visit_id:String}" + (" AND `state` = 'done'" if finished_only else "")
    rows = _rows(
        f"SELECT `id`, `visit_id`, `state`, `stage`, `progress`, `started_at`, `finished_at`, `error`, {out_col} "
        f"FROM {_qtable('runs')} FINAL WHERE {where} ORDER BY `id` DESC LIMIT 1",
        {"visit_id": visit_id},
    )
    if not rows:
        return None
    r = rows[0]
    r["id"] = int(r["id"])
    r["output"] = json.loads(r["output"]) if (with_output and r.get("output")) else None
    return r


# --- edits & signatures ---------------------------------------------------------------------
def edits(visit_id: str) -> dict:
    out: dict[str, dict] = {}
    rows = _rows(
        f"SELECT `visit_id`, `item_id`, `value`, `status`, `note`, `by`, `at`, `locked`, `is_deleted`, `version` "
        f"FROM {_qtable('edits')} FINAL WHERE `visit_id` = {{visit_id:String}} AND `is_deleted` = 0",
        {"visit_id": visit_id},
    )
    for r in rows:
        r.pop("is_deleted", None)
        r.pop("version", None)
        r["value"] = json.loads(r["value"]) if r["value"] else None
        r["locked"] = bool(r["locked"])
        out[r["item_id"]] = r
    return out


def put_edit(visit_id: str, item_id: str, value: dict, status: str, note: str, by: str, locked: bool = False) -> None:
    _insert(
        "edits",
        [[
            visit_id,
            item_id,
            json.dumps(value) if value is not None else None,
            status,
            note,
            by,
            time.strftime("%Y-%m-%d %H:%M"),
            int(bool(locked)),
            0,
            _next_version(),
        ]],
        list(_EDIT_COLS),
    )


def delete_edit(visit_id: str, item_id: str) -> None:
    _insert(
        "edits",
        [[visit_id, item_id, None, "", "", "", "", 0, 1, _next_version()]],
        list(_EDIT_COLS),
    )


def delete_locked_edits(visit_id: str, item_ids: list[str]) -> None:
    if not item_ids:
        return
    with _lock:
        rows = _rows(
            f"SELECT `item_id` FROM {_qtable('edits')} FINAL "
            f"WHERE `visit_id` = {{visit_id:String}} AND `is_deleted` = 0 AND `locked` = 1",
            {"visit_id": visit_id},
        )
        locked_ids = {r["item_id"] for r in rows}
        targets = [iid for iid in dict.fromkeys(item_ids) if iid in locked_ids]
        if targets:
            _insert(
                "edits",
                [[visit_id, iid, None, "", "", "", "", 0, 1, _next_version()] for iid in targets],
                list(_EDIT_COLS),
            )


def signatures(visit_id: str) -> dict:
    rows = _rows(
        f"SELECT `item_id`, `name`, `at`, `is_deleted`, `version` "
        f"FROM {_qtable('signatures')} FINAL WHERE `visit_id` = {{visit_id:String}} AND `is_deleted` = 0",
        {"visit_id": visit_id},
    )
    return {r["item_id"]: {"name": r["name"], "at": r["at"]} for r in rows}


def put_signature(visit_id: str, item_id: str, name: str) -> None:
    _insert(
        "signatures",
        [[visit_id, item_id, name, time.strftime("%Y-%m-%d %H:%M"), 0, _next_version()]],
        list(_SIGNATURE_COLS),
    )


def delete_signature(visit_id: str, item_id: str) -> None:
    _insert(
        "signatures",
        [[visit_id, item_id, "", "", 1, _next_version()]],
        list(_SIGNATURE_COLS),
    )


# --- homeowner requests ---------------------------------------------------------------------
def requests(visit_id: str) -> list[dict]:
    rows = _rows(
        f"SELECT `id`, `visit_id`, `target_key`, `item_id`, `part_id`, `kind`, `prompt`, `options`, "
        f"`status`, `answer`, `created_at`, `updated_at` "
        f"FROM {_qtable('requests')} FINAL WHERE `visit_id` = {{visit_id:String}} ORDER BY `created_at`, `id`",
        {"visit_id": visit_id},
    )
    for r in rows:
        r["options"] = json.loads(r["options"] or "[]")
        r["answer"] = json.loads(r["answer"]) if r["answer"] else None
    return rows


def get_request(request_id: str) -> Optional[dict]:
    rows = _rows(
        f"SELECT `id`, `visit_id`, `target_key`, `item_id`, `part_id`, `kind`, `prompt`, `options`, "
        f"`status`, `answer`, `created_at`, `updated_at` "
        f"FROM {_qtable('requests')} FINAL WHERE `id` = {{request_id:String}} LIMIT 1",
        {"request_id": request_id},
    )
    if not rows:
        return None
    r = rows[0]
    r["options"] = json.loads(r["options"] or "[]")
    r["answer"] = json.loads(r["answer"]) if r["answer"] else None
    return r


def add_request(
    visit_id: str,
    target_key: str,
    item_id: str,
    part_id: Optional[str],
    kind: str,
    prompt: str,
    options: list,
) -> str:
    rid = new_id()
    now = time.time()
    _insert(
        "requests",
        [[
            rid,
            visit_id,
            target_key,
            item_id,
            part_id,
            kind,
            prompt,
            json.dumps(options),
            "draft",
            None,
            now,
            now,
            _next_version(),
        ]],
        [*_REQUEST_COLS, "version"],
    )
    return rid


def update_request(request_id: str, **fields: Any) -> None:
    if "answer" in fields and fields["answer"] is not None and not isinstance(fields["answer"], str):
        fields["answer"] = json.dumps(fields["answer"])
    if "options" in fields and not isinstance(fields["options"], str):
        fields["options"] = json.dumps(fields["options"])
    fields["updated_at"] = time.time()
    with _lock:
        rows = _rows(
            f"SELECT `id`, `visit_id`, `target_key`, `item_id`, `part_id`, `kind`, `prompt`, `options`, "
            f"`status`, `answer`, `created_at`, `updated_at` "
            f"FROM {_qtable('requests')} FINAL WHERE `id` = {{request_id:String}} LIMIT 1",
            {"request_id": request_id},
        )
        if not rows:
            return
        row = rows[0]
        for k, val in fields.items():
            if k not in _REQUEST_COLS:
                raise ValueError(f"Unknown request field: {k!r}")
            row[k] = val
        _insert(
            "requests",
            [[*(row[c] for c in _REQUEST_COLS), _next_version()]],
            [*_REQUEST_COLS, "version"],
        )


# --- Gemini response cache ------------------------------------------------------------------
def cache_get(key: str) -> Any:
    rows = _rows(
        f"SELECT `value` FROM {_qtable('llm_cache')} FINAL WHERE `key` = {{key:String}} LIMIT 1",
        {"key": key},
    )
    return json.loads(rows[0]["value"]) if rows else None


def cache_put(key: str, value: Any, stage: str, model: str) -> None:
    _insert(
        "llm_cache",
        [[key, json.dumps(value), stage, model, time.time(), _next_version()]],
        ["key", "value", "stage", "model", "created_at", "version"],
    )
