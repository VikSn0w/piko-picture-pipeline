"""Start from a reference: private image uploads that seed img2img jobs.

An upload is decoded, orientation-fixed, stripped of metadata, downscaled to a
budget SDXL handles comfortably and re-encoded as PNG. Only the owner can read,
use or delete it, and a reference in use by an active job cannot be deleted.
"""

import base64
import binascii
import io
import json
import secrets
import time
from uuid import UUID, uuid4

from fastapi import HTTPException
from PIL import Image, ImageOps, UnidentifiedImageError

from backend import config, state
from backend.database import connect
from backend.models import ReferenceGeneration, ReferenceUpload

MAX_PER_USER = 20
MAX_PIXELS_IN = 64_000_000  # decompression-bomb guard, checked on the header
MAX_SIDE_BUDGET = 1536      # stored size fits within 1536 x 1536 pixels
MAX_ACTIVE_PER_USER = 4     # shared with revisions: same img2img queue pressure
FORMATS = {"PNG", "JPEG", "WEBP"}
PREFIX = "ref:"


def reference_path(reference_id: str):
    return config.REFERENCES / f"{reference_id}.png"


def _normalise(data: str) -> Image.Image:
    try:
        raw = base64.b64decode(data, validate=True)
        image = Image.open(io.BytesIO(raw))
        if image.format not in FORMATS:
            raise HTTPException(422, "Reference must be a PNG, JPEG or WebP image")
        if image.width * image.height > MAX_PIXELS_IN:
            raise HTTPException(422, "Reference image is too large")
        image = ImageOps.exif_transpose(image).convert("RGB")
    except (binascii.Error, ValueError, UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise HTTPException(422, "Reference is not a valid base64 image") from None

    scale = min(1.0, (MAX_SIDE_BUDGET * MAX_SIDE_BUDGET / (image.width * image.height)) ** 0.5)
    # SDXL's VAE works on multiples of 8: round down rather than let ComfyUI crop silently.
    width = max(64, int(image.width * scale) // 8 * 8)
    height = max(64, int(image.height * scale) // 8 * 8)
    if (width, height) != image.size:
        image = image.resize((width, height), Image.Resampling.LANCZOS)
    return image


def create_reference(body: ReferenceUpload, user_id: str) -> dict:
    image = _normalise(body.image)
    reference_id = str(uuid4())
    with connect() as db:
        count = db.execute("SELECT COUNT(*) FROM reference_images WHERE user_id=?", (user_id,)).fetchone()[0]
        if count >= MAX_PER_USER:
            raise HTTPException(429, f"At most {MAX_PER_USER} reference images can be stored; delete one first")
        path = reference_path(reference_id)
        temporary = path.with_suffix(".tmp")
        image.save(temporary, "PNG")
        temporary.replace(path)
        db.execute("INSERT INTO reference_images (id, user_id, created, width, height) VALUES (?, ?, ?, ?, ?)",
                   (reference_id, user_id, time.time(), image.width, image.height))
    return {"id": reference_id, "width": image.width, "height": image.height}


def list_references(user_id: str) -> list[dict]:
    """The caller's references, newest first; `in_use` = an active job still needs it (cannot be deleted)."""
    marks = ",".join("?" for _ in state.ACTIVE)
    with connect() as db:
        rows = db.execute(
            f"SELECT r.id, r.width, r.height, r.created, EXISTS ("
            f"SELECT 1 FROM generations g WHERE g.user_id=r.user_id AND g.state IN ({marks}) "
            f"AND (g.source_image='{PREFIX}' || r.id OR json_extract(g.settings, '$.character') = r.id "
            f"OR json_extract(g.settings, '$.face') = r.id)) AS in_use "
            f"FROM reference_images r WHERE r.user_id=? ORDER BY r.created DESC, r.rowid DESC",
            (*state.ACTIVE, user_id),
        ).fetchall()
    return [{"id": row["id"], "width": row["width"], "height": row["height"],
             "created": row["created"], "in_use": bool(row["in_use"])} for row in rows]


def get_reference(reference_id: UUID, user_id: str):
    """(row, path) of the caller's own reference, or 404 (never reveals other users')."""
    with connect() as db:
        row = db.execute("SELECT * FROM reference_images WHERE id=? AND user_id=?",
                         (str(reference_id), user_id)).fetchone()
    path = reference_path(row["id"]) if row else None
    if not row or not path.is_file():
        raise HTTPException(404, "Reference not found")
    return row, path


def delete_reference(reference_id: UUID, user_id: str) -> None:
    row, path = get_reference(reference_id, user_id)
    marker = f"{PREFIX}{row['id']}"
    with connect() as db:
        active = db.execute(
            f"SELECT 1 FROM generations WHERE user_id=? AND (source_image=? OR json_extract(settings, '$.character') = ? "
            f"OR json_extract(settings, '$.face') = ?) AND state IN ({','.join('?' for _ in state.ACTIVE)}) LIMIT 1",
            (user_id, marker, row["id"], row["id"], *state.ACTIVE),
        ).fetchone()
        if active:
            raise HTTPException(409, "Reference is used by a queued or running job")
        db.execute("DELETE FROM reference_images WHERE id=?", (row["id"],))
    path.unlink(missing_ok=True)


def create_reference_job(body: ReferenceGeneration, user_id: str) -> dict:
    row, _path = get_reference(body.reference_id, user_id)
    seed = body.seed if body.seed is not None else secrets.randbelow(2147483648)
    settings = body.model_dump(mode="json", exclude={"reference_id"})
    settings.update(seed=seed, width=row["width"], height=row["height"], batch=1)
    new_id = str(uuid4())
    with connect() as db:
        active = db.execute(
            f"SELECT COUNT(*) FROM generations WHERE user_id=? AND kind IN ('img2img','inpaint') "
            f"AND state IN ({','.join('?' for _ in state.ACTIVE)})",
            (user_id, *state.ACTIVE),
        ).fetchone()[0]
        if active >= MAX_ACTIVE_PER_USER:
            raise HTTPException(429, f"At most {MAX_ACTIVE_PER_USER} image-to-image jobs can be queued at once")
        db.execute("""
            INSERT INTO generations (id, created, settings, state, kind, source_image, user_id)
            VALUES (?, ?, ?, 'waiting', 'img2img', ?, ?)
        """, (new_id, time.time(), json.dumps(settings), f"{PREFIX}{row['id']}", user_id))
    return {"id": new_id, "seed": seed}
