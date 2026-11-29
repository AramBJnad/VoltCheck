"""Only JPEG, PNG and WebP may reach Pillow's decoders (Aikido pillow CVEs: EPS, FlashPix, TIFF)."""
import io

import pytest
from PIL import Image

from app.pipeline.ingest import SAFE_IMAGE_FORMATS


def _encode(fmt: str) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), "orange").save(buf, fmt)
    return buf.getvalue()


@pytest.mark.parametrize("fmt", ["JPEG", "PNG", "WEBP"])
def test_allowed_formats_open(fmt):
    img = Image.open(io.BytesIO(_encode(fmt)), formats=SAFE_IMAGE_FORMATS)
    img.load()
    assert img.format == fmt


@pytest.mark.parametrize("fmt", ["TIFF", "BMP", "GIF"])
def test_other_formats_rejected(fmt):
    with pytest.raises(Image.UnidentifiedImageError):
        Image.open(io.BytesIO(_encode(fmt)), formats=SAFE_IMAGE_FORMATS)


def test_eps_bytes_rejected():
    eps = b"%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 8 8\nshowpage\n"
    with pytest.raises(Image.UnidentifiedImageError):
        Image.open(io.BytesIO(eps), formats=SAFE_IMAGE_FORMATS)
