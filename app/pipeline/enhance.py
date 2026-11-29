"""Photo enhancer for blurry photos.

The original photo is never changed: the enhanced copy is saved next to it as <stem>.enhanced.jpg and read
again by the photo model. The original's quality verdict (blurry) is kept, so the photo is still flagged.

PHOTO_ENHANCER:
- gemini: AI restoration with MODEL_ENHANCER (an image model). Told not to add, remove or change content,
  but an AI model can still invent detail, so readings from such a copy are marked "verify".
- pillow: sharpening and contrast in code. Never invents detail, helps less.
- off:    no enhancement, only the flag.
Any failure of the gemini enhancer falls back to pillow.
"""
from __future__ import annotations

import io
import json
import logging
from pathlib import Path

from PIL import Image, ImageFilter, ImageOps

from ..config import settings
from .ingest import SAFE_IMAGE_FORMATS

log = logging.getLogger("copilot.enhance")
MAX_PX = 2400

PROMPT = (
    "Restore this photo from a building site visit: remove blur and noise, correct exposure and glare as far as "
    "possible. Keep the exact framing. Do NOT add, remove, move or change any object, label, text or number. If a "
    "text or number cannot be recovered, leave it unreadable. Return only the restored photo."
)


def _jpeg(img: Image.Image) -> bytes:
    img = img.convert("RGB")
    img.thumbnail((MAX_PX, MAX_PX))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=92)
    return buf.getvalue()


def _pillow(data: bytes) -> bytes:
    img = Image.open(io.BytesIO(data), formats=SAFE_IMAGE_FORMATS).convert("RGB")
    img = ImageOps.autocontrast(img, cutoff=1)
    img = img.filter(ImageFilter.MedianFilter(3))                                  # tame noise before sharpening
    img = img.filter(ImageFilter.UnsharpMask(radius=2.5, percent=180, threshold=2))
    img = img.filter(ImageFilter.UnsharpMask(radius=1, percent=80, threshold=1))   # fine edges (text)
    return _jpeg(img)


def _gemini(data: bytes) -> bytes:
    from google.genai import types
    from ..gemini.client import _get_client
    client = _get_client()
    resp = client.models.generate_content(
        model=settings.model_enhancer,
        contents=[types.Part.from_bytes(data=data, mime_type="image/jpeg"), PROMPT],
        config=types.GenerateContentConfig(response_modalities=["IMAGE"], temperature=0),
    )
    for cand in resp.candidates or []:
        for part in (cand.content.parts if cand.content else []) or []:
            blob = getattr(part, "inline_data", None)
            if blob is not None and blob.data:
                return _jpeg(Image.open(io.BytesIO(blob.data), formats=SAFE_IMAGE_FORMATS))
    raise RuntimeError(f"{settings.model_enhancer} returned no image")


def enhance(upload: dict) -> tuple[bytes, str]:
    """Return (enhanced JPEG bytes, method used). Cached next to the original."""
    src = Path(upload["path"])
    out = src.with_name(src.stem + ".enhanced.jpg")
    meta = src.with_name(src.stem + ".enhanced.json")
    wanted = settings.photo_enhancer
    if out.exists() and meta.exists():
        info = json.loads(meta.read_text(encoding="utf-8"))
        if info.get("requested") == wanted:
            return out.read_bytes(), info["method"]
    data = src.read_bytes()
    method, result = None, None
    if wanted == "gemini":
        try:
            result, method = _gemini(data), f"gemini:{settings.model_enhancer}"
        except Exception as exc:
            log.warning("AI enhancement failed for %s, using pillow: %s", upload.get("filename"), exc)
    if result is None:
        result, method = _pillow(data), "pillow"
    out.write_bytes(result)
    meta.write_text(json.dumps({"requested": wanted, "method": method}), encoding="utf-8")
    return result, method


def enhanced_path(upload: dict) -> Path | None:
    src = Path(upload["path"])
    p = src.with_name(src.stem + ".enhanced.jpg")
    return p if p.exists() else None
