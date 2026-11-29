"""Gradium speech for the chat panel: speech-to-text for questions, text-to-speech for answers. Key stays on the server.

Speech-to-text: POST GRADIUM_URL with the raw audio bytes, header x-api-key, query json_config={"language": ...}.
The answer is newline-delimited JSON; messages of type "text" carry the words. One speaker (the engineer),
so Gradium's lack of speaker separation does not matter here.

Text-to-speech: POST GRADIUM_TTS_URL with JSON {text, voice_id, output_format, only_audio: true}; the body is raw
audio. The free plan allows 1,500 characters per session, so long answers are split at sentence boundaries,
synthesised one request each as 24 kHz PCM, joined and wrapped in one WAV header. Results are cached on disk.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import struct
import time

import httpx

from ..config import settings

log = logging.getLogger("copilot.gradium")
LANGUAGES = ("en", "de", "fr", "es", "pt")
MAX_BYTES = 25 * 1024 * 1024
TYPES = {b"RIFF": "audio/wav", b"OggS": "audio/ogg"}


class SpeechError(ValueError):
    pass


def _content_type(data: bytes) -> str:
    ct = TYPES.get(data[:4])
    if not ct:
        raise SpeechError("Send the recording as WAV or Ogg/Opus.")
    return ct


def parse(ndjson: str) -> str:
    words = []
    for line in ndjson.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        if msg.get("type") == "error":
            raise SpeechError(f"Gradium: {msg.get('message', 'transcription failed')}")
        if msg.get("type") == "text" and msg.get("text"):
            words.append(msg["text"].strip())
    text = " ".join(w for w in words if w)
    return text[:1].upper() + text[1:] if text else ""


def transcribe(data: bytes, language: str = "") -> str:
    if not settings.gradium_api_key:
        raise SpeechError("GRADIUM_API_KEY is not set. Add it to .env and restart.")
    if not data:
        raise SpeechError("The recording is empty.")
    if len(data) > MAX_BYTES:
        raise SpeechError("The recording is too long. Keep questions under a few minutes.")
    lang = (language or settings.gradium_language or "en").lower()
    if lang not in LANGUAGES:
        lang = "en"
    t0 = time.time()
    try:
        r = httpx.post(settings.gradium_url, content=data, timeout=120,
                       params={"json_config": json.dumps({"language": lang})},
                       headers={"x-api-key": settings.gradium_api_key, "Content-Type": _content_type(data)})
    except httpx.HTTPError as exc:
        raise SpeechError(f"Could not reach Gradium ({exc}).") from exc
    if r.status_code == 401:
        raise SpeechError("Gradium rejected the API key (GRADIUM_API_KEY).")
    if r.status_code != 200:
        raise SpeechError(f"Gradium error {r.status_code}: {r.text[:200]}")
    text = parse(r.text)
    log.info("gradium: %d bytes -> %d chars in %.1fs", len(data), len(text), time.time() - t0)
    if not text:
        raise SpeechError("No speech was recognised. Try again a little closer to the microphone.")
    return text


# --- text-to-speech ---------------------------------------------------------------------------
# Gradium flagship voices per language (docs.gradium.ai, voice library). GRADIUM_VOICE overrides all of them.
VOICES = {"en": "Bla6SbVMczYnOhfK", "de": "MxhgvuHuUER7qjmL", "fr": "0fvH6XAKvA748v2v",
          "es": "zQ07ICK7Zqh1EGIq", "pt": "PFqBlOXTW2ah2iBK"}
TTS_RATE = 24000
CHUNK_CHARS = 1400          # below the free plan's 1,500 characters per session
MAX_SPEECH_CHARS = 4000     # about five minutes of speech
_MARKER = re.compile(r"\[(?:item|flag|photo|t|request|visit|seg):[^\]\s]+\]")


def speech_text(answer: str) -> str:
    """What a person would read out: no citation markers, markdown or decoration."""
    t = _MARKER.sub("", answer or "")
    t = re.sub(r"^\s*#{1,6}\s*|^\s*>\s?", "", t, flags=re.M)        # headings, quotes
    t = re.sub(r"^\s*[-*•]\s+", "", t, flags=re.M)                 # list bullets
    t = t.replace("_", " ")                                         # snake_case keys read as words
    t = re.sub(r"^\s*([-*_])\1{2,}\s*$", "", t, flags=re.M)
    t = re.sub(r"[^\w\s.,;:!?'\"()%/+\-–—€°äöüÄÖÜßéèàçñãõ]", " ", t)   # emojis and symbols
    t = re.sub(r"\s+([.,;:!?])", r"\1", t)
    t = re.sub(r"[ \t]+", " ", t)
    t = "\n".join(line.strip() for line in t.split("\n"))
    t = re.sub(r"\n{2,}", "\n", t).strip()
    if len(t) > MAX_SPEECH_CHARS:
        cut = t.rfind(". ", 0, MAX_SPEECH_CHARS)
        t = t[: cut + 1 if cut > 0 else MAX_SPEECH_CHARS]
    return t


def chunks(text: str, size: int = CHUNK_CHARS) -> list[str]:
    """Split at sentence (then word) boundaries into pieces of at most `size` characters."""
    out, cur = [], ""
    for sent in re.split(r"(?<=[.!?])\s+|\n+", text):
        sent = sent.strip()
        while len(sent) > size:  # a very long sentence: split at the last space that fits
            cut = sent.rfind(" ", 0, size)
            cut = cut if cut > 0 else size
            pieces = [sent[:cut].strip(), sent[cut:].strip()]
            if cur:
                out.append(cur)
                cur = ""
            out.append(pieces[0])
            sent = pieces[1]
        if not sent:
            continue
        if cur and len(cur) + 1 + len(sent) > size:
            out.append(cur)
            cur = sent
        else:
            cur = f"{cur} {sent}".strip()
    if cur:
        out.append(cur)
    return out


def wav(pcm: bytes, rate: int = TTS_RATE) -> bytes:
    return (b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVEfmt " +
            struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16) + b"data" + struct.pack("<I", len(pcm)) + pcm)


def voice_for(language: str) -> str:
    return settings.gradium_voice or VOICES.get((language or "").lower(), VOICES["en"])


def _tts_chunk(text: str, voice: str) -> bytes:
    try:
        r = httpx.post(settings.gradium_tts_url, timeout=120,
                       json={"text": text, "voice_id": voice, "output_format": f"pcm_{TTS_RATE}", "only_audio": True},
                       headers={"x-api-key": settings.gradium_api_key})
    except httpx.HTTPError as exc:
        raise SpeechError(f"Could not reach Gradium ({exc}).") from exc
    if r.status_code == 401 or "revoked" in r.text[:200]:
        raise SpeechError("Gradium rejected the API key (GRADIUM_API_KEY).")
    if r.status_code != 200:
        raise SpeechError(f"Gradium error {r.status_code}: {r.text[:200]}")
    ctype = r.headers.get("content-type", "")
    if "json" in ctype or r.content[:1] == b"{":
        raise SpeechError(f"Gradium: {r.text[:200]}")
    return r.content


PART_CHARS = 300        # the panel plays sentence-sized parts one after another ...
FIRST_PART_CHARS = 120  # ... and the first one is short: Gradium needs about half the audio length to make it


def speech_parts(answer: str) -> list[str]:
    text = speech_text(answer)
    if not text:
        return []
    first = chunks(text, FIRST_PART_CHARS)[0]
    rest = text[len(first):].strip() if text.startswith(first) else " ".join(chunks(text, FIRST_PART_CHARS)[1:])
    return [first] + (chunks(rest, PART_CHARS) if rest else [])


def speak(text: str, language: str = "") -> bytes:
    """WAV audio of `text` (already speech text). Cached by text and voice, so replaying costs nothing."""
    if not settings.gradium_api_key:
        raise SpeechError("GRADIUM_API_KEY is not set. Add it to .env and restart.")
    if not text.strip():
        raise SpeechError("There is nothing to read out.")
    voice = voice_for(language or settings.gradium_language)
    key = hashlib.sha256(f"{voice}|{TTS_RATE}|{text}".encode()).hexdigest()[:32]
    folder = settings.data_dir / "tts"
    path = folder / f"{key}.wav"
    if path.exists():
        return path.read_bytes()
    t0 = time.time()
    pieces = chunks(text)
    pcm = b"".join(_tts_chunk(p, voice) for p in pieces)
    audio = wav(pcm)
    folder.mkdir(parents=True, exist_ok=True)
    path.write_bytes(audio)
    log.info("gradium tts: %d chars in %d request(s) -> %.1fs of audio in %.1fs",
             len(text), len(pieces), len(pcm) / (TTS_RATE * 2), time.time() - t0)
    return audio
