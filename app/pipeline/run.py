"""Orchestrates S0-S8 for a visit.

`start(visit_id)` runs the full pipeline in a background thread. Every Gemini answer is cached, so a
re-run after new uploads only pays for new photos/transcripts and segments whose evidence changed.
`finalize(visit_id)` re-applies S6-S8 (no model calls) after engineer edits and signatures.
"""
from __future__ import annotations

import logging
import threading
import time
import traceback

from .. import db
from ..checklist.compile import compile_checklist
from ..checklist.engine import evaluate
from ..checklist.model import Checklist
from ..config import settings
from . import canonical, fill, flags, index, photos, requests, transcript
from .ingest import load_transcript

log = logging.getLogger("copilot.run")
_running: dict[str, threading.Thread] = {}
_lock = threading.Lock()


def _checklist(visit: dict):
    cl = Checklist.model_validate(visit["template"])
    return cl, compile_checklist(cl, visit["template"])


FORM_PRODUCTS = {"PV": "pv", "Heat pump": "heat_pump", "Battery": "battery", "Wallbox": "wallbox"}


def products_out_of_scope(form_scope: list[str], analyses: list[dict]) -> set[str]:
    """Products that are clearly not wanted. The engineer's scope in the form wins; otherwise the latest
    statement in the conversation. 'deferred' (maybe later) keeps a product in scope."""
    if form_scope:
        listed = {FORM_PRODUCTS[s] for s in form_scope if s in FORM_PRODUCTS}
        return set(FORM_PRODUCTS.values()) - listed
    latest: dict[str, tuple[float, str]] = {}
    for a in analyses:
        for sc in a.get("scope", []):
            t = sc["evidence"].get("timeSeconds") or 0.0
            if sc["product"] not in latest or t >= latest[sc["product"]][0]:
                latest[sc["product"]] = (t, sc["status"])
    return {p for p, (_, status) in latest.items() if status == "not_wanted"}


def _fact_list(compiled, canon: dict) -> list[dict]:
    """One entry per factKey for the prompts (question + options)."""
    seen: dict[str, dict] = {}
    for ref in compiled.fillable:
        c = canon.get(ref.item_id)
        if not c or c.get("sensitive"):
            continue
        f = seen.setdefault(c["factKey"], {"factKey": c["factKey"], "question": c["question"], "options": "",
                                           "photo": "photo" in c["answerableFrom"]})
        if ref.options and not f["options"]:
            f["options"] = "; ".join(o["text"] for o in ref.options)
    return list(seen.values())


def is_running(visit_id: str) -> bool:
    with _lock:
        t = _running.get(visit_id)
        return bool(t and t.is_alive())


_pending: set[str] = set()


def start(visit_id: str) -> bool:
    """Start a run, or queue one more if a run is already going (new uploads arrived mid-run)."""
    with _lock:
        t = _running.get(visit_id)
        if t and t.is_alive():
            _pending.add(visit_id)
            return False
        t = threading.Thread(target=_run_and_repeat, args=(visit_id,), daemon=True, name=f"run-{visit_id}")
        _running[visit_id] = t
        t.start()
        return True


def _run_and_repeat(visit_id: str) -> None:
    while True:
        _run(visit_id)
        with _lock:
            if visit_id not in _pending:
                return
            _pending.discard(visit_id)


def _run(visit_id: str) -> None:
    run_id = db.start_run(visit_id)
    errors: list[str] = []
    t0 = time.time()

    def stage(name: str, progress: float):
        db.update_run(run_id, stage=name, progress=round(progress, 3))

    try:
        visit = db.get_visit(visit_id)
        form = visit["form"]
        cl, compiled = _checklist(visit)

        stage("Compiling the checklist", 0.05)
        canon = canonical.build(compiled)
        facts = _fact_list(compiled, canon)
        photo_facts = [f for f in facts if f["photo"]]

        photo_uploads = [u for u in db.uploads(visit_id) if u["kind"] in ("photo", "homeowner_photo")]
        stage(f"Sorting photos (0/{len(photo_uploads)})", 0.1)
        triage = photos.triage_all(
            photo_uploads, compiled.slots, photo_facts,
            on_progress=lambda n, tot: stage(f"Sorting photos ({n}/{tot})", 0.1 + 0.35 * n / max(tot, 1)))
        errors += [f"Photo {u['filename']}: {triage[u['id']]['error']}" for u in photo_uploads if triage.get(u["id"], {}).get("error")]

        tr_uploads = [u for u in db.uploads(visit_id) if u["kind"] in ("transcript", "homeowner_answer")]
        analyses = []
        for i, u in enumerate(tr_uploads, 1):
            stage(f"Reading transcripts ({i}/{len(tr_uploads)})", 0.45 + 0.2 * (i - 1) / max(len(tr_uploads), 1))
            try:
                analyses.append(transcript.analyse(u, load_transcript(u), facts, compiled.slots))
            except Exception as exc:
                errors.append(f"Transcript {u['filename']}: {exc}")
        # slots the consultant announced photos for break near-ties between slots of one item
        announced = frozenset(m["slotPartId"] for a in analyses for m in a["manifest"] if m.get("slotPartId") not in (None, "none"))
        assignment = photos.assign_slots(photo_uploads, triage, compiled.slots, announced)

        stage("Filling the checklist", 0.65)
        reg = fill.build_evidence(analyses, photo_uploads, triage, assignment, compiled, form.get("notes", ""))
        scope = form.get("scope") or []
        context = (
            f"Checklist type: {cl.type}. Visit date: {form.get('visitDate', '')}.\n"
            + (f"Engineer says the visit covers: {', '.join(scope)}. Items only needed for products not listed are not_applicable.\n"
               if scope else "Detect from the evidence which products are in scope (only not_wanted takes a product out; deferred stays in).\n")
        )
        out_of_scope = products_out_of_scope(scope, analyses)
        s5, fill_errors = fill.fill_all(
            compiled, canon, reg, assignment, photo_uploads, context,
            on_progress=lambda n, tot: stage(f"Filling the checklist ({n}/{tot} segments)", 0.65 + 0.25 * n / max(tot, 1)),
            triage=triage, out_of_scope=out_of_scope)
        errors += fill_errors
        gaps = fill.manifest_gaps(analyses, assignment)

        raw = {
            "canonical": canon,
            "photos": [{"id": u["id"], "filename": u["filename"], "kind": u["kind"], "meta": u["meta"],
                        "triage": triage.get(u["id"], {}),
                        "assignedTo": [pid for pid, uids in assignment.items() if u["id"] in uids]} for u in photo_uploads],
            "transcripts": [{"uploadId": a["uploadId"], "kind": a["kind"], "meetingName": a["meetingName"], "roles": a["roles"],
                             "scope": a["scope"], "facts": a["facts"], "manifest": a["manifest"], "risks": a["risks"],
                             "dropped": a["dropped"]} for a in analyses],
            "assignment": assignment, "s5": s5, "gaps": gaps,
        }
        meta = {"mock": settings.mock, "seconds": round(time.time() - t0, 1), "errors": errors,
                "models": {"triage": settings.model_triage, "secondLook": settings.model_second_look if settings.second_look else None,
                           "enhancer": (settings.model_enhancer if settings.photo_enhancer == "gemini" else settings.photo_enhancer),
                           "transcript": settings.model_transcript, "fill": settings.model_fill,
                           "compiler": settings.model_compiler, "requests": settings.model_requests}}
        stage("Checking status and flags", 0.92)
        output = {"raw": raw, "meta": meta}
        output["final"] = _final(visit, cl, compiled, raw, word=True)
        db.update_run(run_id, state="done", stage="Done", progress=1.0, finished_at=time.time(), output=output)
        index.index_visit(visit_id)  # S9: search index for the chat panel (never raises)
    except Exception as exc:
        log.error("run %s failed: %s", visit_id, traceback.format_exc())
        db.update_run(run_id, state="error", stage="Failed", error=str(exc), finished_at=time.time())


def _final(visit: dict, cl, compiled, raw: dict, word: bool) -> dict:
    vid = visit["id"]
    ev = evaluate(cl, compiled, raw["s5"], db.edits(vid), db.signatures(vid))
    uploads = [p for p in raw["photos"]]
    triage = {p["id"]: p["triage"] for p in uploads}
    analyses = raw["transcripts"]
    fl = flags.build(uploads, triage, analyses, ev["items"], compiled, raw.get("gaps", []), raw["assignment"])
    reqs = requests.sync(vid, compiled, raw["canonical"], ev["items"], word=word,
                         retake=requests.bad_slots(raw["photos"], raw["assignment"]))
    return {**ev, "flags": fl, "requests": reqs}


def finalize(visit_id: str) -> dict | None:
    """Recompute S6-S8 from the last finished run (after edits/signatures). No model calls."""
    run = db.latest_run(visit_id, finished_only=True)
    if not run or not run.get("output"):
        return None
    visit = db.get_visit(visit_id)
    cl, compiled = _checklist(visit)
    out = run["output"]
    out["final"] = _final(visit, cl, compiled, out["raw"], word=False)
    db.update_run(run["id"], output=out)
    index.index_visit(visit_id)
    return out
