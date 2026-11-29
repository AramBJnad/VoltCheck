"""S9: search index for the engineer's chat panel.

Turns a visit's latest result into flat rows in ClickHouse (db.idx_docs), one row per: visit, segment,
checklist item, flag, photo, transcript line and homeowner request. Each (re)index writes a new generation;
searches only read the newest one. Runs after every pipeline run and every engineer edit, and once at
start-up for visits that have no index yet (backfill), so past and new visits can all be asked about.
"""
from __future__ import annotations

import logging
import threading
from pathlib import Path

from .. import db
from .ingest import load_transcript

log = logging.getLogger("copilot.index")
_lock = threading.Lock()


def _fmt(t) -> str:
    t = float(t or 0)
    return f"{int(t // 60)}:{int(t % 60):02d}"


def _short(filename: str) -> str:
    """Gemini_Generated_Image_qej4l7qej4l7qej4.jpeg -> qej4l7; other names stay as they are."""
    stem = Path(filename or "").stem
    return stem[23:29] if stem.startswith("Gemini_Generated_Image_") and len(stem) >= 29 else stem


def _ev(e: dict, photo_names: dict) -> dict:
    """Compact evidence for the model and the UI chips."""
    if e.get("type") == "transcript":
        return {"type": "transcript", "sourceId": e.get("sourceId"), "segment": e.get("segment"),
                "timeSeconds": e.get("timeSeconds"), "role": e.get("role") or e.get("speaker"), "quote": e.get("quote", "")}
    if e.get("type") == "photo":
        return {"type": "photo", "photoId": e.get("photoId"), "name": photo_names.get(e.get("photoId"), _short(e.get("file", ""))),
                "observation": e.get("observation", "")}
    return {"type": e.get("type", "other"), "note": e.get("note") or e.get("observation") or ""}


def _ev_text(evs: list[dict]) -> str:
    out = []
    for e in evs:
        if e["type"] == "transcript":
            out.append(f"{_fmt(e.get('timeSeconds'))} {e.get('role')}: \"{e.get('quote', '')}\"")
        elif e["type"] == "photo":
            out.append(f"photo {e.get('name')}: {e.get('observation', '')}")
        elif e.get("note"):
            out.append(f"{e['type']}: {e['note']}")
    return " | ".join(out)


def _value_text(it: dict, value: dict, photo_names: dict) -> str:
    if not value:
        return ""
    parts = {p["id"]: p for p in it.get("parts") or []}
    if "partId" in value:
        return parts.get(value["partId"], {}).get("text", "") if value["partId"] else ""
    if "partIds" in value:
        return ", ".join(parts.get(p, {}).get("text", p) for p in value["partIds"])
    if "slots" in value:
        return "; ".join(f"{parts.get(k, {}).get('title', k)}: {', '.join(photo_names.get(u, u) for u in v) or 'no photo'}"
                         for k, v in value["slots"].items())
    return value.get("text") or ""


def build_docs(visit: dict, output: dict | None, reqs: list[dict], uploads: list[dict]) -> list[dict]:
    form, vid = visit["form"], visit["id"]
    docs: list[dict] = []
    final = (output or {}).get("final") or {}
    raw = (output or {}).get("raw") or {}
    photo_names = {p["id"]: _short(p["filename"]) for p in raw.get("photos", [])}
    tpl_items = {it["id"]: (b["name"], s["name"], it) for b in visit["template"].get("blocks", [])
                 for s in b.get("segments", []) for it in s.get("items", [])}

    items = final.get("items") or {}
    counts: dict[str, int] = {}
    for r in items.values():
        counts[r.get("status", "?")] = counts.get(r.get("status", "?"), 0) + 1
    flags = final.get("flags") or []
    high = [f["text"] for f in flags if f.get("level") == "high"]
    docs.append({"kind": "visit", "ref_id": vid, "title": form.get("visitRef", vid), "status": visit.get("checklist_type", ""),
                 "text": f"Visit {form.get('visitRef', '')} on {form.get('visitDate', '')} by {form.get('engineerName', '')}"
                         f"{', homeowner ' + form['homeownerName'] if form.get('homeownerName') else ''}. "
                         f"Checklist {visit.get('checklist_type', '')} {form.get('templateName', '')}. "
                         f"Scope: {', '.join(form.get('scope') or []) or 'from the conversation'}. "
                         f"Item statuses: {', '.join(f'{k} {v}' for k, v in sorted(counts.items())) or 'not run yet'}. "
                         f"High flags: {'; '.join(high) or 'none'}. Notes: {form.get('notes') or '-'}",
                 "extra": {"visitDate": form.get("visitDate"), "engineerName": form.get("engineerName"),
                           "homeownerName": form.get("homeownerName"), "checklistType": visit.get("checklist_type"),
                           "counts": counts, "hasResult": bool(final)}})

    for s in final.get("segments") or []:
        state = ("hidden" if not s.get("visible") else "locked" if s.get("locked") else "complete" if s.get("complete")
                 else "ready_to_sign" if s.get("readyToSign") else "open")
        blockers = [tpl_items.get(b, ("", "", {"title": b}))[2].get("title", b) for b in s.get("blockers", [])]
        docs.append({"kind": "segment", "ref_id": f"seg:{s['blockIndex']}:{s['segmentIndex']}",
                     "title": f"{s['blockName']} > {s['segmentName']}", "status": state,
                     "text": f"{s.get('doneTasks', 0)}/{s.get('requiredTasks', 0)} required tasks done. "
                             f"Open required: {', '.join(blockers) or 'none'}. Optional open: {len(s.get('optionalOpen') or [])}.",
                     "extra": {"blockers": s.get("blockers", []), "optionalOpen": s.get("optionalOpen", [])}})

    for iid, r in items.items():
        block, seg, it = tpl_items.get(iid, ("", "", {"title": iid}))
        val = _value_text(it, r.get("value") or {}, photo_names)
        evs = [_ev(e, photo_names) for e in r.get("evidence") or []]
        alts = [{"value": _value_text(it, a.get("value") or {}, photo_names),
                 "evidence": [_ev(e, photo_names) for e in a.get("evidence") or []]} for a in r.get("alternatives") or []]
        docs.append({"kind": "item", "ref_id": iid, "title": f"{seg} > {it.get('title', iid)}", "status": r.get("status", ""),
                     "text": f"Answer: {val or '-'}. {r.get('note') or ''} Evidence: {_ev_text(evs) or 'none'}."
                             + (f" Alternatives: {'; '.join(a['value'] for a in alts)}." if alts else ""),
                     "extra": {"block": block, "segment": seg, "itemType": r.get("itemType") or it.get("type"),
                               "value": val, "confidence": r.get("confidence"), "note": r.get("note", ""),
                               "source": r.get("source", ""), "evidence": evs[:10], "alternatives": alts[:4]}})

    for f in flags:
        evs = [_ev(e, photo_names) for e in f.get("evidence") or []]
        docs.append({"kind": "flag", "ref_id": f["id"], "title": f["text"], "status": f.get("level", ""),
                     "text": f"{f['text']} Signs: {', '.join(f.get('cues') or []) or '-'}. Evidence: {_ev_text(evs) or 'none'}.",
                     "extra": {"cues": f.get("cues", []), "evidence": evs[:8]}})

    slot_titles = {p["id"]: f"{it.get('title', '')} > {p.get('title', '')}" for _, _, it in tpl_items.values()
                   for p in it.get("parts") or []}
    for p in raw.get("photos", []):
        t = p.get("triage") or {}
        q = [k for k, v in (t.get("quality") or {}).items() if v is True]
        slots = [slot_titles.get(s, s) for s in p.get("assignedTo", [])]
        docs.append({"kind": "photo", "ref_id": p["id"], "title": f"photo {photo_names.get(p['id'])} ({p['filename']})",
                     "status": t.get("category", ""),
                     "text": f"{t.get('caption', '')} Building: {t.get('building', 'unclear')}. Quality issues: {', '.join(q) or 'none'}. "
                             f"Readings: {t.get('readings') or '-'}. Risks: {', '.join(t.get('riskCues') or []) or 'none'}. "
                             f"In slots: {'; '.join(slots) or 'none (unplaced)'}.",
                     "extra": {"name": photo_names.get(p["id"]), "filename": p["filename"], "kind": p.get("kind"),
                               "quality": q, "readings": t.get("readings") or {}, "slots": slots,
                               "enhanced": bool(t.get("enhanced"))}})

    roles = {t["uploadId"]: t.get("roles") or {} for t in raw.get("transcripts", [])}
    for u in uploads:
        if u["kind"] not in ("transcript", "homeowner_answer"):
            continue
        try:
            tr = load_transcript(u)
        except Exception as exc:  # a missing file must not break the index
            log.warning("index: transcript %s unreadable: %s", u["id"], exc)
            continue
        rmap = roles.get(u["id"], {})
        for s in tr.get("segments", []):
            role = rmap.get(s["speaker"], "")
            docs.append({"kind": "transcript", "ref_id": f"{u['id']}:{s['index']}",
                         "title": f"{tr.get('meetingName', '')} {_fmt(s['timeSeconds'])} {s['speaker']}{' (' + role + ')' if role else ''}",
                         "status": role or "unknown", "text": s["text"], "time_s": float(s["timeSeconds"]),
                         "extra": {"sourceId": u["id"], "segment": s["index"], "speaker": s["speaker"], "role": role,
                                   "meetingName": tr.get("meetingName", ""), "voiceMemo": (u.get("meta") or {}).get("source") == "voice_memo"}})

    for r in reqs:
        docs.append({"kind": "request", "ref_id": r["id"], "title": r.get("prompt", ""), "status": r.get("status", ""),
                     "text": f"{r.get('kind', '')} request: {r.get('prompt', '')}"
                             + (f" Answer: {r['answer']}" if r.get("answer") else ""),
                     "extra": {"requestKind": r.get("kind"), "itemId": r.get("item_id"), "partId": r.get("part_id")}})
    return docs


def index_visit(visit_id: str) -> bool:
    """(Re)index one visit from its latest finished run. Never raises: the chat is a helper, not the pipeline."""
    try:
        with _lock:
            visit = db.get_visit(visit_id)
            if not visit:
                return False
            run = db.latest_run(visit_id, finished_only=True)
            docs = build_docs(visit, (run or {}).get("output"), db.requests(visit_id), db.uploads(visit_id))
            db.index_write(visit_id, (run or {}).get("id") or 0, docs)
            return True
    except Exception as exc:
        log.warning("index: visit %s failed: %s", visit_id, exc)
        return False


def ensure_indexed(visit_id: str) -> None:
    if visit_id not in db.index_visit_runs():
        index_visit(visit_id)


def backfill() -> int:
    """Index every visit whose newest finished run is not indexed yet (past visits, or after a crash)."""
    done = 0
    try:
        indexed = db.index_visit_runs()
        for v in db.list_visits():
            run = db.latest_run(v["id"], finished_only=True, with_output=False)
            rid = (run or {}).get("id") or 0
            if indexed.get(v["id"]) != rid or v["id"] not in indexed:
                done += index_visit(v["id"])
    except Exception as exc:
        log.warning("index backfill stopped: %s", exc)
    log.info("index backfill: %d visit(s) indexed", done)
    return done
