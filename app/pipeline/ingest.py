"""S0: validate and normalise uploads. Code only."""
from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
from typing import Optional

from PIL import ExifTags, Image, ImageOps

from .. import db

PHOTO_TYPES = {"image/jpeg", "image/png", "image/webp"}
SAFE_IMAGE_FORMATS = ("JPEG", "PNG", "WEBP")  # Pillow decoders allowed for untrusted bytes
MODEL_MAX_PX = 1600     # size sent to Gemini
STORE_MAX_PX = 2400     # size kept for the engineer
THUMB_PX = 420


class IngestError(ValueError):
    pass


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def parse_transcript(data: bytes, filename: str) -> dict:
    """Reonic transcript format: {meetingName, segments: [{timeSeconds, speaker, text}]} (transcript-1.json)."""
    try:
        raw = json.loads(data.decode("utf-8-sig"))
    except Exception as exc:
        raise IngestError(f"{filename}: not valid JSON ({exc}).") from exc
    if not isinstance(raw, dict) or not isinstance(raw.get("segments"), list) or not raw["segments"]:
        raise IngestError(f"{filename}: expected an object with a non-empty 'segments' list.")
    segs = []
    for i, s in enumerate(raw["segments"]):
        if not isinstance(s, dict) or not isinstance(s.get("text"), str):
            raise IngestError(f"{filename}: segment {i} has no text.")
        try:
            t = float(s.get("timeSeconds", 0))
        except (TypeError, ValueError):
            raise IngestError(f"{filename}: segment {i} has an invalid timeSeconds.")
        segs.append({"index": i, "timeSeconds": t, "speaker": str(s.get("speaker", "Unknown")), "text": s["text"].strip()})
    return {"meetingName": str(raw.get("meetingName") or Path(filename).stem), "segments": segs}


def _exif_time(img: Image.Image) -> Optional[str]:
    try:
        exif = img.getexif()
        tags = {ExifTags.TAGS.get(k, k): v for k, v in exif.items()}
        sub = exif.get_ifd(0x8769) if hasattr(exif, "get_ifd") else {}
        tags.update({ExifTags.TAGS.get(k, k): v for k, v in (sub or {}).items()})
        return str(tags.get("DateTimeOriginal") or tags.get("DateTime") or "") or None
    except Exception:
        return None


def _jpeg(img: Image.Image, max_px: int, quality: int = 88) -> bytes:
    im = img.copy()
    im.thumbnail((max_px, max_px))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=quality, optimize=True)  # re-encoding drops EXIF, including GPS
    return buf.getvalue()


def store_photo(visit_id: str, data: bytes, filename: str, kind: str = "photo", meta: Optional[dict] = None) -> Optional[str]:
    """Validate, strip EXIF, store full + model + thumb versions. Returns upload id, or None if a duplicate."""
    digest = sha256(data)
    if any(u["sha256"] == digest for u in db.uploads(visit_id) if u["kind"] in ("photo", "homeowner_photo")):
        return None
    try:
        img = Image.open(io.BytesIO(data), formats=SAFE_IMAGE_FORMATS)  # never reach EPS/FPX/TIFF decoders
        img.load()
    except Exception as exc:
        raise IngestError(f"{filename}: not a readable image (JPEG, PNG or WebP).") from exc
    taken = _exif_time(img)
    img = ImageOps.exif_transpose(img).convert("RGB")
    folder = db.visit_dir(visit_id) / "photos"
    folder.mkdir(exist_ok=True)
    stem = digest[:16]
    (folder / f"{stem}.jpg").write_bytes(_jpeg(img, STORE_MAX_PX))
    (folder / f"{stem}.model.jpg").write_bytes(_jpeg(img, MODEL_MAX_PX, 85))
    (folder / f"{stem}.thumb.jpg").write_bytes(_jpeg(img, THUMB_PX, 80))
    info = {"width": img.width, "height": img.height, "taken": taken, **(meta or {})}
    return db.add_upload(visit_id, kind, filename, str(folder / f"{stem}.jpg"), digest, "image/jpeg", info)


def store_transcript(visit_id: str, data: bytes, filename: str, kind: str = "transcript") -> Optional[str]:
    return _store_parsed(visit_id, parse_transcript(data, filename), filename, kind, {})


def _store_parsed(visit_id: str, parsed: dict, filename: str, kind: str, extra_meta: dict) -> Optional[str]:
    digest = sha256(json.dumps(parsed, sort_keys=True).encode())
    if any(u["sha256"] == digest for u in db.uploads(visit_id) if u["kind"] in ("transcript", "homeowner_answer", "note")):
        return None
    folder = db.visit_dir(visit_id) / "transcripts"
    folder.mkdir(exist_ok=True)
    path = folder / f"{digest[:16]}.json"
    path.write_text(json.dumps(parsed, ensure_ascii=False, indent=1), encoding="utf-8")
    return db.add_upload(visit_id, kind, filename, str(path), digest, "application/json",
                         {"meetingName": parsed["meetingName"], "segments": len(parsed["segments"]), **extra_meta})


def store_voice_memo(visit_id: str, data: bytes, filename: str) -> tuple[Optional[str], list[str]]:
    """Transcribe a voice memo with MODEL_VOICE and store the result as a transcript.

    The original audio is kept next to it. Returns (upload id or None if it was a duplicate, warnings)."""
    from .voice import VoiceError, transcribe
    try:
        result = transcribe(data, filename)
    except VoiceError as exc:
        raise IngestError(str(exc)) from exc
    folder = db.visit_dir(visit_id) / "audio"
    folder.mkdir(exist_ok=True)
    audio = folder / f"{sha256(data)[:16]}{Path(filename).suffix.lower()}"
    audio.write_bytes(data)
    parsed = {"meetingName": result["meetingName"],
              "segments": [{"index": i, **s} for i, s in enumerate(result["segments"])]}
    uid = _store_parsed(visit_id, parsed, filename, "transcript",
                        {"source": "voice_memo", "audioFile": audio.name, "warnings": result["warnings"]})
    return uid, result["warnings"]


def load_transcript(upload: dict) -> dict:
    return json.loads(Path(upload["path"]).read_text(encoding="utf-8"))


def full_image(upload: dict) -> bytes:
    """The stored copy (up to STORE_MAX_PX, EXIF removed), for full-resolution reads."""
    return Path(upload["path"]).read_bytes()


def model_image(upload: dict) -> bytes:
    p = Path(upload["path"])
    return p.with_name(p.stem + ".model.jpg").read_bytes()
