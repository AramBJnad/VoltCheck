"""FastAPI app: engineer API, homeowner portal API and the static web UI."""
from __future__ import annotations

import json
import logging
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from . import db
from .checklist.compile import compile_checklist
from .checklist.model import CHECKLIST_PARENT_TYPES, Checklist, parse_checklist
from .config import EXAMPLE_TEMPLATE, settings
from .pipeline import chat as chat_agent
from .pipeline import gradium
from .pipeline import index as search_index
from .pipeline import run as runner
from .pipeline.enhance import enhanced_path
from .pipeline.ingest import IngestError, store_photo, store_transcript, store_voice_memo
from .pipeline.voice import ACCEPT as VOICE_ACCEPT, VoiceError, mime_for

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
STATIC = Path(__file__).parent / "static"


@asynccontextmanager
async def _lifespan(_app):
    # Past visits get a search index for the chat panel, without blocking start-up.
    threading.Thread(target=search_index.backfill, daemon=True, name="index-backfill").start()
    yield


app = FastAPI(title="VoltCheck", lifespan=_lifespan)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


def _err(status: int, *messages: str):
    raise HTTPException(status_code=status, detail=list(messages))


def _reindex_later(visit_id: str) -> None:
    threading.Thread(target=search_index.index_visit, args=(visit_id,), daemon=True).start()


def _visit(visit_id: str) -> dict:
    v = db.get_visit(visit_id)
    if not v:
        _err(404, "Visit not found.")
    return v


def _example() -> dict:
    return json.loads(EXAMPLE_TEMPLATE.read_text(encoding="utf-8-sig"))


# --- pages ----------------------------------------------------------------------------------
@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/p/{token}")
def portal_page(token: str):
    return FileResponse(STATIC / "portal.html")


# --- meta -----------------------------------------------------------------------------------
@app.get("/api/meta")
def meta():
    example_type = None
    try:
        example_type = _example().get("type")
    except Exception:
        pass
    return {
        "checklistTypes": list(CHECKLIST_PARENT_TYPES), "exampleType": example_type,
        "mock": settings.mock, "geminiReady": settings.gemini_ready,
        "models": {"triage": settings.model_triage, "secondLook": settings.model_second_look, "transcript": settings.model_transcript,
                   "fill": settings.model_fill, "compiler": settings.model_compiler, "requests": settings.model_requests,
                   "fallback": settings.model_fallback, "enhancer": settings.model_enhancer, "voice": settings.model_voice},
        "photoEnhancer": settings.photo_enhancer, "voiceAccept": VOICE_ACCEPT,
    }


@app.get("/api/example-template")
def example_template():
    return _example()


# --- visits ---------------------------------------------------------------------------------
def _named(files: Optional[list[UploadFile]]) -> list[UploadFile]:
    return [f for f in files or [] if f.filename]


async def _store_files(visit_id: str, transcripts: list[UploadFile], photos: list[UploadFile],
                       voice_memos: Optional[list[UploadFile]] = None) -> tuple[int, int, list[str]]:
    """Returns (conversation sources stored, photos stored, errors and warnings)."""
    errors, nt, np_ = [], 0, 0
    for f in _named(transcripts):
        try:
            if store_transcript(visit_id, await f.read(), f.filename):
                nt += 1
        except IngestError as exc:
            errors.append(str(exc))
    for f in _named(voice_memos):
        try:  # transcription takes a while: keep the server responsive
            uid, warnings = await run_in_threadpool(store_voice_memo, visit_id, await f.read(), f.filename)
            errors += warnings
            if uid:
                nt += 1
        except IngestError as exc:
            errors.append(str(exc))
    for f in photos or []:
        if not f.filename:
            continue
        try:
            if store_photo(visit_id, await f.read(), f.filename):
                np_ += 1
        except IngestError as exc:
            errors.append(str(exc))
    return nt, np_, errors


@app.post("/api/visits")
async def create_visit(
    checklistType: str = Form(...),
    useExample: str = Form("false"),
    template: Optional[UploadFile] = File(None),
    visitRef: str = Form(...),
    visitDate: str = Form(...),
    engineerName: str = Form(...),
    homeownerName: str = Form(""),
    homeownerContact: str = Form(""),
    scope: list[str] = Form([]),
    notes: str = Form(""),
    transcripts: list[UploadFile] = File([]),
    voiceMemos: list[UploadFile] = File([]),
    photos: list[UploadFile] = File([]),
):
    if checklistType not in CHECKLIST_PARENT_TYPES:
        _err(422, f"Checklist type must be one of: {', '.join(CHECKLIST_PARENT_TYPES)}.")
    if useExample.lower() == "true":
        raw = _example()
    elif template is not None and template.filename:
        try:
            raw = json.loads((await template.read()).decode("utf-8-sig"))
        except Exception:
            _err(422, "The checklist template is not valid JSON.")
    else:
        _err(422, "Upload a checklist template or use the example.")
    cl, errors = parse_checklist(raw)
    if errors:
        _err(422, "The checklist template does not match checklist.types.ts:", *errors)
    if cl.type != checklistType:
        _err(422, f"The template's type is {cl.type}, but you selected {checklistType}.")
    if _named(transcripts) and _named(voiceMemos):
        _err(422, "Choose either transcript files or voice memos for the conversation, not both.")
    if not _named(transcripts) and not _named(voiceMemos):
        _err(422, "Add the conversation: a meeting transcript (JSON) or a voice memo (audio).")
    for f in _named(voiceMemos):
        try:
            mime_for(f.filename)
        except VoiceError as exc:
            _err(422, str(exc))
    if not [p for p in photos if p.filename]:
        _err(422, "Add at least one photo.")
    for field, value in (("Visit reference", visitRef), ("Visit date", visitDate), ("Engineer name", engineerName)):
        if not value.strip():
            _err(422, f"{field} is required.")

    compiled = compile_checklist(cl, raw)
    form = {"visitRef": visitRef.strip(), "visitDate": visitDate, "engineerName": engineerName.strip(),
            "homeownerName": homeownerName.strip(), "homeownerContact": homeownerContact.strip(),
            "scope": [s for s in scope if s in ("PV", "Heat pump", "Battery", "Wallbox")], "notes": notes.strip(),
            "templateName": cl.name or ""}
    vid = db.create_visit(form, checklistType, raw, compiled.template_hash)
    nt, np_, errors = await _store_files(vid, transcripts, photos, voiceMemos)
    if nt == 0 or np_ == 0:
        _err(422, *(errors or ["No usable transcript, voice memo or photo was uploaded."]))
    runner.start(vid)
    return {"id": vid, "warnings": errors}


@app.get("/api/visits")
def list_visits():
    out = []
    for v in db.list_visits():
        run = db.latest_run(v["id"], with_output=False)
        out.append({"id": v["id"], "createdAt": v["created_at"], "checklistType": v["checklist_type"],
                    "visitRef": v["form"].get("visitRef"), "visitDate": v["form"].get("visitDate"),
                    "homeownerName": v["form"].get("homeownerName"),
                    "run": {k: run[k] for k in ("state", "stage", "progress")} if run else None})
    return out


def _status(visit_id: str) -> dict:
    run = db.latest_run(visit_id, with_output=False)
    if not run:
        return {"state": "none"}
    return {"state": run["state"], "stage": run["stage"], "progress": run["progress"], "error": run["error"],
            "running": runner.is_running(visit_id), "runId": run["id"]}


@app.get("/api/visits/{visit_id}")
def get_visit(visit_id: str):
    v = _visit(visit_id)
    done = db.latest_run(visit_id, finished_only=True)
    return {
        "id": v["id"], "form": v["form"], "checklistType": v["checklist_type"], "template": v["template"],
        "portalUrl": f"{settings.public_base_url}/p/{v['portal_token']}",
        "status": _status(visit_id),
        "output": done["output"] if done else None, "runId": done["id"] if done else None,
        "uploads": [{"id": u["id"], "kind": u["kind"], "filename": u["filename"], "meta": u["meta"]} for u in db.uploads(visit_id)],
        "edits": db.edits(visit_id), "signatures": db.signatures(visit_id), "requests": db.requests(visit_id),
    }


@app.get("/api/visits/{visit_id}/status")
def visit_status(visit_id: str):
    _visit(visit_id)
    return _status(visit_id)


@app.post("/api/visits/{visit_id}/uploads")
async def add_uploads(visit_id: str, transcripts: list[UploadFile] = File([]), photos: list[UploadFile] = File([]),
                      voiceMemos: list[UploadFile] = File([])):
    _visit(visit_id)
    nt, np_, errors = await _store_files(visit_id, transcripts, photos, voiceMemos)
    started = runner.start(visit_id) if (nt or np_) else False
    return {"transcripts": nt, "photos": np_, "warnings": errors, "started": started}


@app.post("/api/visits/{visit_id}/rerun")
def rerun(visit_id: str):
    _visit(visit_id)
    return {"started": runner.start(visit_id)}


# --- engineer edits -------------------------------------------------------------------------
def _compiled(v: dict):
    cl = Checklist.model_validate(v["template"])
    return cl, compile_checklist(cl, v["template"])


def _segment_locked(visit_id: str, compiled, ref) -> bool:
    sigs = db.signatures(visit_id)
    return any(r.item_type == "Signature" and r.locks_segment and r.item_id in sigs
               for r in compiled.segment_items(ref.block_index, ref.segment_index))


def _check_value(visit_id: str, ref, value: dict) -> dict:
    t = ref.item_type
    if t == "Radio":
        pid = value.get("partId")
        if pid is not None and pid not in {o["id"] for o in ref.options}:
            _err(422, "That option is not part of this item.")
        return {"partId": pid}
    if t == "Checkbox":
        pids = value.get("partIds") or []
        if not set(pids) <= {o["id"] for o in ref.options}:
            _err(422, "One of the options is not part of this item.")
        return {"partIds": list(dict.fromkeys(pids))}
    if t == "Freetext":
        text = str(value.get("text") or "")
        if ref.is_single_line:
            text = " ".join(text.split())
        return {"text": text}
    if t == "Image":
        photo_ids = {u["id"] for u in db.uploads(visit_id) if u["kind"] in ("photo", "homeowner_photo")}
        slots = value.get("slots") or {}
        out = {}
        for s in ref.slots:
            ids = [i for i in slots.get(s["id"], []) if i in photo_ids]
            if len(ids) > s["max"]:
                _err(422, f"'{s['title']}' takes at most {s['max']} files.")
            if ids and s["allowed"] not in ("Image", "Both", "All"):
                _err(422, f"'{s['title']}' does not accept images.")
            out[s["id"]] = ids
        return {"slots": out}
    _err(422, "This item cannot be edited.")


@app.put("/api/visits/{visit_id}/items/{item_id}")
async def edit_item(visit_id: str, item_id: str, request: Request):
    v = _visit(visit_id)
    body = await request.json()
    _, compiled = _compiled(v)
    ref = compiled.item(item_id)
    if not ref or ref.item_type not in ("Radio", "Checkbox", "Freetext", "Image"):
        _err(404, "Item not found or not editable.")
    if _segment_locked(visit_id, compiled, ref):
        _err(409, "This segment is signed and locked. Remove the signature to edit it.")
    status = body.get("status", "filled")
    if status not in ("filled", "not_applicable"):
        _err(422, "Status must be filled or not_applicable.")
    value = _check_value(visit_id, ref, body.get("value") or {})
    db.put_edit(visit_id, item_id, value, status, str(body.get("note") or ""), str(body.get("by") or v["form"].get("engineerName", "")))
    return {"output": runner.finalize(visit_id)}


@app.delete("/api/visits/{visit_id}/items/{item_id}")
def unpin_item(visit_id: str, item_id: str):
    v = _visit(visit_id)
    _, compiled = _compiled(v)
    ref = compiled.item(item_id)
    if ref and _segment_locked(visit_id, compiled, ref):
        _err(409, "This segment is signed and locked.")
    db.delete_edit(visit_id, item_id)
    return {"output": runner.finalize(visit_id)}


@app.post("/api/visits/{visit_id}/signatures/{item_id}")
async def sign(visit_id: str, item_id: str, request: Request):
    v = _visit(visit_id)
    body = await request.json()
    name = str(body.get("name") or "").strip()
    if not name:
        _err(422, "Type the name of the person signing.")
    _, compiled = _compiled(v)
    ref = compiled.item(item_id)
    if not ref or ref.item_type != "Signature":
        _err(404, "Signature item not found.")
    done = db.latest_run(visit_id, finished_only=True)
    if ref.locks_segment and done and done.get("output"):
        items = done["output"]["final"]["items"]
        for r in compiled.segment_items(ref.block_index, ref.segment_index):
            res = items.get(r.item_id)
            if res and r.item_type in ("Radio", "Checkbox", "Freetext", "Image") and res.get("status") != "hidden":
                if r.item_id not in db.edits(visit_id):
                    st = "not_applicable" if res["status"] == "not_applicable" else "filled"
                    db.put_edit(visit_id, r.item_id, res["value"], st, "Locked by signature", name, locked=True)
    db.put_signature(visit_id, item_id, name)
    return {"output": runner.finalize(visit_id)}


@app.delete("/api/visits/{visit_id}/signatures/{item_id}")
def unsign(visit_id: str, item_id: str):
    v = _visit(visit_id)
    _, compiled = _compiled(v)
    ref = compiled.item(item_id)
    db.delete_signature(visit_id, item_id)
    if ref and ref.locks_segment and not _segment_locked(visit_id, compiled, ref):
        db.delete_locked_edits(visit_id, [r.item_id for r in compiled.segment_items(ref.block_index, ref.segment_index)])
    return {"output": runner.finalize(visit_id)}


# --- homeowner requests (engineer side) -----------------------------------------------------
@app.put("/api/visits/{visit_id}/requests/{request_id}")
async def update_request(visit_id: str, request_id: str, request: Request):
    _visit(visit_id)
    r = db.get_request(request_id)
    if not r or r["visit_id"] != visit_id:
        _err(404, "Request not found.")
    body = await request.json()
    fields = {}
    if "prompt" in body:
        fields["prompt"] = str(body["prompt"]).strip() or r["prompt"]
    if body.get("status") in ("draft", "approved", "dismissed"):
        fields["status"] = body["status"]
    if fields:
        db.update_request(request_id, **fields)
        _reindex_later(visit_id)
    return db.get_request(request_id)


@app.post("/api/visits/{visit_id}/requests/approve-all")
def approve_all(visit_id: str):
    _visit(visit_id)
    n = 0
    for r in db.requests(visit_id):
        if r["status"] == "draft":
            db.update_request(r["id"], status="approved")
            n += 1
    if n:
        _reindex_later(visit_id)
    return {"approved": n}


# --- chat panel -------------------------------------------------------------------------------
@app.get("/api/visits/{visit_id}/chat")
def chat_history(visit_id: str):
    _visit(visit_id)
    return {"messages": db.chat_history(visit_id, limit=100), "voice": bool(settings.gradium_api_key),
            "languages": list(gradium.LANGUAGES), "language": settings.gradium_language}


@app.post("/api/visits/{visit_id}/chat")
async def chat_ask(visit_id: str, request: Request):
    """Streams newline-delimited JSON: {"type": "status"} lines while the model looks things up, then the answer."""
    _visit(visit_id)
    body = await request.json()

    def stream():
        for event in chat_agent.ask(visit_id, str(body.get("question", ""))):
            yield json.dumps(event, ensure_ascii=False, default=str) + "\n"

    return StreamingResponse(stream(), media_type="application/x-ndjson")


@app.delete("/api/visits/{visit_id}/chat")
def chat_clear(visit_id: str):
    _visit(visit_id)
    db.chat_clear(visit_id)
    return {"cleared": True}


def _answer_parts(visit_id: str, message_id: str) -> list[str]:
    _visit(visit_id)
    msg = db.chat_get(visit_id, message_id)
    if not msg or msg["role"] != "assistant":
        _err(404, "Answer not found.")
    parts = gradium.speech_parts(msg["text"])
    if not parts:
        _err(422, "There is nothing to read out.")
    return parts


@app.get("/api/visits/{visit_id}/chat/{message_id}/speech")
async def chat_speech_parts(visit_id: str, message_id: str):
    """How many sentence-sized parts an answer is read out in (the panel plays them one after another)."""
    return {"parts": len(await run_in_threadpool(_answer_parts, visit_id, message_id))}


@app.get("/api/visits/{visit_id}/chat/{message_id}/speech/{part}")
async def chat_speech(visit_id: str, message_id: str, part: int, lang: str = ""):
    """One part of an answer read out by Gradium text-to-speech (WAV). Only stored answers, not arbitrary text."""
    parts = await run_in_threadpool(_answer_parts, visit_id, message_id)
    if not 0 <= part < len(parts):
        _err(404, "No such part.")
    try:
        audio = await run_in_threadpool(gradium.speak, parts[part], lang)
    except gradium.SpeechError as exc:
        _err(422, str(exc))
    # the server keeps the audio on disk; the browser must not keep parts that a new split could change
    return Response(content=audio, media_type="audio/wav", headers={"Cache-Control": "no-store"})


@app.post("/api/chat/transcribe")
async def chat_transcribe(audio: UploadFile = File(...), language: str = Form("")):
    """Voice question -> text with Gradium. The text goes back to the input box for the engineer to check."""
    try:
        text = await run_in_threadpool(gradium.transcribe, await audio.read(), language)
    except gradium.SpeechError as exc:
        _err(422, str(exc))
    return {"text": text}


# --- files & export -------------------------------------------------------------------------
@app.get("/api/visits/{visit_id}/photos/{upload_id}")
def photo(visit_id: str, upload_id: str, size: str = "thumb"):
    u = db.get_upload(upload_id)
    if not u or u["visit_id"] != visit_id or u["kind"] not in ("photo", "homeowner_photo"):
        _err(404, "Photo not found.")
    p = Path(u["path"])
    if size == "thumb":
        p = p.with_name(p.stem + ".thumb.jpg")
    elif size == "enhanced":
        e = enhanced_path(u)
        if not e:
            _err(404, "This photo has no enhanced copy.")
        p = e
    return FileResponse(p, media_type="image/jpeg")


@app.get("/api/visits/{visit_id}/transcripts/{upload_id}")
def transcript_file(visit_id: str, upload_id: str):
    u = db.get_upload(upload_id)
    if not u or u["visit_id"] != visit_id:
        _err(404, "Transcript not found.")
    return JSONResponse(json.loads(Path(u["path"]).read_text(encoding="utf-8")))


@app.get("/api/visits/{visit_id}/export")
def export(visit_id: str):
    v = _visit(visit_id)
    done = db.latest_run(visit_id, finished_only=True)
    if not done:
        _err(404, "No finished run yet.")
    out, raw = done["output"], done["output"]["raw"]
    body = {
        "visitId": visit_id, "runId": done["id"], "checklistType": v["checklist_type"], "templateHash": v["template_hash"],
        "items": out["final"]["items"], "segments": out["final"]["segments"], "signatures": out["final"]["signatures"],
        "flags": out["final"]["flags"],
        "requests": [{k: r[k] for k in ("id", "target_key", "item_id", "part_id", "kind", "prompt", "status", "answer")}
                     for r in out["final"]["requests"]],
        "photos": [{"photoId": p["id"], "file": p["filename"], "category": p["triage"].get("category"),
                    "quality": p["triage"].get("quality"), "assignedTo": p["assignedTo"]} for p in raw["photos"]],
        "meta": out["meta"],
    }
    return JSONResponse(body, headers={"Content-Disposition": f'attachment; filename="visit-{visit_id}.json"'})


# --- homeowner portal -----------------------------------------------------------------------
def _by_token(token: str) -> dict:
    v = db.visit_by_token(token)
    if not v:
        _err(404, "This link is not valid.")
    return v


@app.get("/api/portal/{token}")
def portal(token: str):
    v = _by_token(token)
    reqs = [r for r in db.requests(v["id"]) if r["status"] in ("approved", "answered")]
    first = (v["form"].get("homeownerName") or "").split(" ")[0]
    return {"greetingName": first, "requests": [
        {"id": r["id"], "kind": r["kind"], "prompt": r["prompt"], "status": r["status"],
         "options": [o for o in r["options"] if "id" in o], "multi": any(o.get("multi") for o in r["options"])}
        for r in reqs]}


@app.post("/api/portal/{token}/requests/{request_id}")
async def portal_answer(token: str, request_id: str, photo: Optional[UploadFile] = File(None),
                        partIds: str = Form(""), text: str = Form("")):
    v = _by_token(token)
    r = db.get_request(request_id)
    if not r or r["visit_id"] != v["id"] or r["status"] not in ("approved", "answered"):
        _err(404, "This request is not open.")
    _, compiled = _compiled(v)
    ref = compiled.item(r["item_id"])
    if r["kind"] == "photo":
        if photo is None or not photo.filename:
            _err(422, "Choose a photo to upload.")
        try:
            uid = store_photo(v["id"], await photo.read(), photo.filename, kind="homeowner_photo",
                              meta={"requestId": request_id, "targetPartId": r["part_id"]})
        except IngestError as exc:
            _err(422, str(exc))
        answer = {"photoId": uid}
    else:
        if r["kind"] == "choice":
            try:
                chosen = [p for p in json.loads(partIds or "[]") if p in {o["id"] for o in ref.options}]
            except Exception:
                chosen = []
            if not chosen:
                _err(422, "Pick an answer.")
            answer_text = ", ".join(o["text"] for o in ref.options if o["id"] in chosen)
            answer = {"partIds": chosen, "text": answer_text}
        else:
            if not text.strip():
                _err(422, "Type an answer.")
            answer_text = text.strip()
            answer = {"text": answer_text}
        payload = {"meetingName": "Homeowner portal answers", "segments": [
            {"timeSeconds": 0, "speaker": "Homeowner (portal)",
             "text": f"Question: {ref.title}. Answer: {answer_text}"}]}
        store_transcript(v["id"], json.dumps(payload).encode("utf-8"), f"portal-{request_id}.json", kind="homeowner_answer")
    db.update_request(request_id, status="answered", answer=answer)
    runner.start(v["id"])
    return {"ok": True}
