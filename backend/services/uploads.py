"""Stand-alone upscale: enlarge an image the user provides, without any generation.

The upload is decoded, orientation-fixed, stripped of metadata and re-encoded as PNG at its own size (no
downscale: the point is to keep every pixel), then upscaled by the same RealESRGAN job as a Gallery upscale.
The file lives in config.UPLOADS only while the job is active and is deleted when the job ends.
"""

import base64
import binascii
import io
import json
import re
import time
from uuid import uuid4

from fastapi import HTTPException
from PIL import Image, ImageOps, UnidentifiedImageError

from backend import config, state
from backend.database import connect

PREFIX = "up:"
FORMATS = {"PNG", "JPEG", "WEBP"}
MAX_PIXELS_IN = 64_000_000        # decompression-bomb guard, checked on the header
MAX_NATIVE_PIXELS = 33_554_432    # the model always works at 4x: same ceiling as a Gallery upscale
MAX_SOURCE_PIXELS = MAX_NATIVE_PIXELS // 16
MIN_SIDE = 16
MAX_ACTIVE_PER_USER = 8


def upload_path(upload_id: str):
    return config.UPLOADS / f"{upload_id}.png"


def _normalise(data: str) -> Image.Image:
    try:
        raw = base64.b64decode(data, validate=True)
        image = Image.open(io.BytesIO(raw))
        if image.format not in FORMATS:
            raise HTTPException(422, "The image must be a PNG, JPEG or WebP file")
        if image.width * image.height > MAX_PIXELS_IN:
            raise HTTPException(422, "The image is too large")
        return ImageOps.exif_transpose(image).convert("RGB")
    except (binascii.Error, ValueError, UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise HTTPException(422, "Not a valid base64 image") from None


def _label(name: str) -> str:
    stem = re.sub(r"\.[A-Za-z0-9]{2,5}$", "", name.strip())
    stem = re.sub(r"[^\w .\-()]", "", stem)[:60].strip()
    return f"Uploaded image: {stem}" if stem else "Uploaded image"


def create_upscale_upload(body, user_id: str) -> dict:
    image = _normalise(body.image)
    width, height = image.size
    if min(width, height) < MIN_SIDE:
        raise HTTPException(422, f"The image is too small: each side needs at least {MIN_SIDE} px")
    if width * height > MAX_SOURCE_PIXELS:
        raise HTTPException(
            422, f"The image is too large for the upscaler: {width}x{height} ({width * height / 1e6:.1f} MP), "
                 f"the limit is {MAX_SOURCE_PIXELS / 1e6:.1f} MP (about 1448x1448)")

    upload_id = str(uuid4())
    refine = None
    if body.refine:
        from backend.services.tiles import refine_settings
        refine = refine_settings(width * body.scale, height * body.scale, body.refine_model, None, body.refine_strength)
    settings = {
        "model": "upscale", "prompt": _label(body.name), "negative": "", "width": width * body.scale,
        "height": height * body.scale, "steps": 0, "cfg": 0, "seed": 0, "batch": 1, "sampler": "euler",
        "scheduler": "normal", "clip_skip": None, "loras": [], "hires": None,
    }
    if refine:
        settings["refine"] = refine
    with connect() as db:
        active = db.execute(
            f"SELECT COUNT(*) FROM generations WHERE user_id=? AND kind='upscale' AND source_image LIKE 'up:%' "
            f"AND state IN ({','.join('?' for _ in state.ACTIVE)})", (user_id, *state.ACTIVE)).fetchone()[0]
        if active >= MAX_ACTIVE_PER_USER:
            raise HTTPException(429, f"At most {MAX_ACTIVE_PER_USER} uploaded images can wait for the upscaler at once")
        path = upload_path(upload_id)
        temporary = path.with_suffix(".tmp")
        image.save(temporary, "PNG")
        temporary.replace(path)
        db.execute("""
            INSERT INTO generations (id, created, settings, state, kind, source_image, scale, user_id)
            VALUES (?, ?, ?, 'waiting', 'upscale', ?, ?, ?)
        """, (upload_id, time.time(), json.dumps(settings), f"{PREFIX}{upload_id}", body.scale, user_id))
    return {"id": upload_id, "width": width * body.scale, "height": height * body.scale}


def release(job_id: str) -> None:
    """Deletes the stored input of a finished upscale job (nothing for any other job)."""
    with connect() as db:
        row = db.execute("SELECT source_image FROM generations WHERE id=?", (str(job_id),)).fetchone()
    source = row["source_image"] if row else None
    if source and source.startswith(PREFIX):
        upload_path(source.removeprefix(PREFIX)).unlink(missing_ok=True)
