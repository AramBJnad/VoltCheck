"""Voice memos: turn an audio recording into a Reonic transcript with MODEL_VOICE (gemini-3.5-transcribe).

Verbatim mode with speaker diarization and timestamps, so the result has the same shape as an uploaded
transcript ({meetingName, segments: [{timeSeconds, speaker, text}]}) and flows through S3-S5 unchanged.
"""
from __future__ import annotations

import hashlib
import io
import logging
import time
from pathlib import Path

from .. import db
from ..config import settings
from ..gemini.client import GeminiError, _sem

log = logging.getLogger("copilot.voice")

AUDIO_TYPES = {
    ".m4a": "audio/m4a", ".mp3": "audio/mpeg", ".wav": "audio/wav", ".aac": "audio/aac", ".ogg": "audio/ogg",
    ".oga": "audio/ogg", ".opus": "audio/opus", ".webm": "audio/webm", ".flac": "audio/flac", ".aiff": "audio/aiff",
    ".aif": "audio/aiff",
}
ACCEPT = ",".join(sorted(AUDIO_TYPES)) + ",audio/*"
MAX_BYTES = 200 * 1024 * 1024
# With diarization and timestamps the model transcribes at most 30 minutes and silently drops the rest.
MAX_SECONDS = 30 * 60
INLINE_MAX_BYTES = 15 * 1024 * 1024  # larger memos go through the Files API
_CACHE_VERSION = "v1"
_client = None


class VoiceError(ValueError):
    pass


def mime_for(filename: str) -> str:
    mime = AUDIO_TYPES.get(Path(filename).suffix.lower())
    if not mime:
        raise VoiceError(f"{filename}: not a supported voice memo. Use one of: {', '.join(sorted(AUDIO_TYPES))}.")
    return mime


def _seconds(offset) -> float | None:
    """Offsets arrive as strings like '12.340s'."""
    if offset is None:
        return None
    try:
        return float(str(offset).strip().rstrip("s"))
    except ValueError:
        return None


def _segments(response) -> list[dict]:
    segs: list[dict] = []
    names: dict[str, str] = {}  # model labels (spk:0, spk:1) -> Speaker 1, Speaker 2 in order of appearance

    def _speaker(label: str | None) -> str:
        return names.setdefault(label or "", f"Speaker {len(names) + 1}")

    parts = []
    for cand in response.candidates or []:
        parts += [p for p in ((cand.content and cand.content.parts) or []) if p.audio_transcription]
        if parts:
            break
    for p in parts:
        t = p.audio_transcription
        text = (t.text or "").strip()
        if not text and t.words:
            text = " ".join(w.word or "" for w in t.words).strip()
        if not text:
            continue
        start = _seconds(t.start_offset)
        if start is None and t.words:
            start = _seconds(t.words[0].start_offset)
        end = _seconds(t.end_offset)
        if end is None and t.words:
            end = _seconds(t.words[-1].end_offset)
        speaker = _speaker(t.speaker_label)
        if segs and segs[-1]["speaker"] == speaker and segs[-1]["_end"] is not None and start is not None \
                and start - segs[-1]["_end"] < 1.0 and len(segs[-1]["text"]) < 400:
            segs[-1]["text"] += " " + text  # same speaker kept talking: one segment
            segs[-1]["_end"] = end
            continue
        segs.append({"timeSeconds": round(start or 0.0, 2), "speaker": speaker, "text": text, "_end": end})
    if not segs and (response.text or "").strip():
        segs.append({"timeSeconds": 0.0, "speaker": "Speaker 1", "text": response.text.strip(), "_end": None})
    return segs


def _mock(filename: str) -> list[dict]:
    """Tests only (GEMINI_MOCK=true): a fixed two-speaker conversation."""
    return [
        {"timeSeconds": 0.0, "speaker": "Speaker 1", "text": f"Voice memo {filename}: we are looking at the meter cabinet.", "_end": 4.0},
        {"timeSeconds": 4.5, "speaker": "Speaker 2", "text": "It is in the basement.", "_end": 6.0},
    ]


def _get_client():
    """The transcription config is only accepted on the v1beta API, so this client pins it."""
    global _client
    if _client is None:
        if not settings.gemini_api_key:
            raise GeminiError("GEMINI_API_KEY is not set. Add it to .env and restart.")
        from google import genai
        _client = genai.Client(api_key=settings.gemini_api_key, http_options={"api_version": "v1beta"})
    return _client


def _call(data: bytes, mime: str, filename: str, force_files_api: bool = False):
    from google.genai import types
    client = _get_client()
    cfg = types.GenerateContentConfig(audio_transcription_config=types.AudioTranscriptionConfig(
        mode=types.AudioTranscriptionConfigMode.VERBATIM, diarization=True, word_timestamp=True))
    if len(data) <= INLINE_MAX_BYTES and not force_files_api:
        return client.models.generate_content(model=settings.model_voice, config=cfg,
                                              contents=[types.Part.from_bytes(data=data, mime_type=mime)])
    uploaded = client.files.upload(file=io.BytesIO(data), config=types.UploadFileConfig(mime_type=mime, display_name=filename))
    try:
        for _ in range(60):  # audio is usually ACTIVE at once; wait briefly if it is still processing
            state = str(getattr(uploaded, "state", "") or "")
            if "PROCESSING" not in state:
                break
            time.sleep(1)
            uploaded = client.files.get(name=uploaded.name)
        if "FAILED" in str(getattr(uploaded, "state", "") or ""):
            raise GeminiError(f"Gemini could not process the audio file {filename}.")
        return client.models.generate_content(model=settings.model_voice, contents=[uploaded], config=cfg)
    finally:
        try:
            client.files.delete(name=uploaded.name)
        except Exception as exc:  # the file expires on its own after 48 h
            log.warning("could not delete uploaded audio %s: %s", uploaded.name, exc)


def transcribe(data: bytes, filename: str) -> dict:
    """Return {meetingName, segments, warnings}. Raises VoiceError with a message for the engineer."""
    mime = mime_for(filename)
    if not data:
        raise VoiceError(f"{filename}: the file is empty.")
    if len(data) > MAX_BYTES:
        raise VoiceError(f"{filename}: larger than {MAX_BYTES // (1024 * 1024)} MB. Split the recording.")

    key = "voice:" + hashlib.sha256(b"|".join([_CACHE_VERSION.encode(), settings.model_voice.encode(),
                                                hashlib.sha256(data).digest()])).hexdigest()
    if settings.mock:
        segs = _mock(filename)
    else:
        segs = db.cache_get(key)
        if segs is None:
            last: Exception | None = None
            for attempt in range(2):
                try:
                    with _sem:
                        t0 = time.time()
                        segs = _segments(_call(data, mime, filename))
                        log.info("voice memo %s via %s in %.1fs: %d segments", filename, settings.model_voice,
                                 time.time() - t0, len(segs))
                    break
                except GeminiError as exc:
                    if "GEMINI_API_KEY" in str(exc):
                        raise VoiceError(str(exc)) from exc
                    last = exc
                except Exception as exc:  # network, quota, unsupported audio
                    last = exc
                log.warning("voice memo %s attempt %d failed: %s", filename, attempt + 1, last)
                time.sleep(2)
            else:
                raise VoiceError(f"{filename}: transcription failed ({last}).")
            if segs:
                db.cache_put(key, segs, stage="voice_memo", model=settings.model_voice)
    if not segs:
        raise VoiceError(f"{filename}: no speech was recognised in the recording.")

    warnings = []
    last_end = max((s.get("_end") or s["timeSeconds"]) for s in segs)
    if last_end >= MAX_SECONDS - 15:
        warnings.append(f"{filename}: only the first 30 minutes can be transcribed with speakers. "
                        "Split longer recordings and add the rest with 'Add voice memo'.")
    return {"meetingName": f"{Path(filename).stem} (voice memo)",
            "segments": [{k: v for k, v in s.items() if k != "_end"} for s in segs],
            "warnings": warnings}
