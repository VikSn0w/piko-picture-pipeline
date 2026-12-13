"""Image Corrector, phase A: manual revisions (img2img / inpaint) of a completed image.

A revision is a derived job in the shared generations queue, like an upscale:
the source file is never modified, the result is a new image, and
parent_job_id links it back so the revision tree can be rebuilt.
"""

import base64
import binascii
import io
import json
import secrets
import time
from uuid import uuid4

from fastapi import HTTPException
from PIL import Image, UnidentifiedImageError

from backend import config, state
from backend.database import connect
from backend.models import RevisionRequest
from backend.services.detail import detail_boxes

MAX_DEPTH = 5            # revisions of revisions; stops unbounded correction chains
MAX_ACTIVE_PER_USER = 4  # waiting/running revisions per user
MAX_SOURCE_PIXELS = 2048 * 2048  # SDXL on an upscaled 16 MP source is slow and VRAM-hungry
REVISION_KINDS = ("img2img", "inpaint")
DEFAULT_DENOISE = {"img2img": 0.5, "inpaint": 0.75}
DETAIL_DENOISE = 0.45  # a detail pass refines what is there; a high value would change the identity


def _depth(db, job_id: str) -> int:
    depth = 0
    parent = db.execute("SELECT parent_job_id FROM generations WHERE id=?", (job_id,)).fetchone()
    while parent and parent["parent_job_id"] and depth <= MAX_DEPTH:
        depth += 1
        parent = db.execute("SELECT parent_job_id FROM generations WHERE id=?",
                            (parent["parent_job_id"],)).fetchone()
    return depth


def _decode_mask(data: str, size: tuple[int, int]) -> Image.Image:
    try:
        raw = base64.b64decode(data, validate=True)
        mask = Image.open(io.BytesIO(raw))
        if mask.format != "PNG":
            raise HTTPException(422, "Mask must be a PNG")
        # Header-only check before decoding pixels: rejects bombs and wrong sizes.
        if mask.size != size:
            raise HTTPException(422, f"Mask must be {size[0]}x{size[1]}, the size of the source image")
        mask = mask.convert("L")
    except (binascii.Error, ValueError, UnidentifiedImageError, OSError):
        raise HTTPException(422, "Mask is not a valid base64 PNG") from None
    if mask.getextrema()[1] < 128:
        raise HTTPException(422, "Mask is empty: paint the area to repaint in white")
    return mask


def create_revision_job(row, path, body: RevisionRequest, user_id: str, extra_settings: dict | None = None) -> dict:
    with Image.open(path) as image:
        size = image.size
    if size[0] * size[1] > MAX_SOURCE_PIXELS:
        raise HTTPException(422, "Source image too large to revise; revise the original instead of an upscale")
    mask = _decode_mask(body.mask, size) if body.mode == "inpaint" else None

    settings = json.loads(row["settings"])
    seed = body.seed if body.seed is not None else secrets.randbelow(2147483648)
    settings.update({
        "prompt": body.prompt if body.prompt is not None else settings["prompt"],
        "negative": body.negative if body.negative is not None else settings.get("negative", ""),
        "steps": body.steps or settings["steps"],
        "seed": seed,
        "width": size[0],
        "height": size[1],
        "batch": 1,
        "denoise": body.denoise if body.denoise is not None
        else DETAIL_DENOISE if body.detail else DEFAULT_DENOISE[body.mode],
    })
    if mask:
        settings.update(mask_grow=body.mask_grow, mask_feather=body.mask_feather)
    if mask and body.detail:
        settings["detail_boxes"] = [list(box) for box in detail_boxes(mask, body.mask_grow + body.mask_feather)]
    settings.update(extra_settings or {})

    new_id = str(uuid4())
    mask_name = f"{new_id}_mask.png" if mask else None

    with connect() as db:
        if _depth(db, row["id"]) + 1 > MAX_DEPTH:
            raise HTTPException(409, f"Revision depth limit reached ({MAX_DEPTH}); start again from an earlier image")
        active = db.execute(
            f"SELECT COUNT(*) FROM generations WHERE user_id=? AND kind IN ('img2img','inpaint') "
            f"AND state IN ({','.join('?' for _ in state.ACTIVE)})",
            (user_id, *state.ACTIVE),
        ).fetchone()[0]
        if active >= MAX_ACTIVE_PER_USER:
            raise HTTPException(429, f"At most {MAX_ACTIVE_PER_USER} revisions can be queued at once")
        if mask:
            temporary = config.MASKS / (mask_name + ".tmp")
            mask.save(temporary, "PNG")
            temporary.replace(config.MASKS / mask_name)
        db.execute("""
            INSERT INTO generations
            (id, created, settings, state, kind, source_image, parent_job_id, mask_image, user_id)
            VALUES (?, ?, ?, 'waiting', ?, ?, ?, ?, ?)
        """, (new_id, time.time(), json.dumps(settings), body.mode, path.name, row["id"], mask_name, user_id))

    return {"id": new_id, "seed": seed}


def revision_tree(job_id: str, user_id: str) -> dict:
    """The whole tree the job belongs to: root plus every descendant, oldest first."""
    from backend.services.gallery import serialize

    with connect() as db:
        current = db.execute("SELECT id, parent_job_id FROM generations WHERE id=? AND user_id=?",
                             (job_id, user_id)).fetchone()
        if not current:
            raise HTTPException(404, "Job not found")
        for _ in range(MAX_DEPTH + 1):
            if not current["parent_job_id"]:
                break
            parent = db.execute("SELECT id, parent_job_id FROM generations WHERE id=? AND user_id=?",
                                (current["parent_job_id"], user_id)).fetchone()
            if not parent:
                break
            current = parent
        rows = db.execute("""
            WITH RECURSIVE tree(id, level) AS (
                SELECT ?, 0
                UNION ALL
                SELECT g.id, tree.level + 1 FROM generations g JOIN tree ON g.parent_job_id = tree.id
                WHERE g.user_id = ? AND tree.level < ?
            )
            SELECT g.* FROM generations g JOIN tree USING (id) ORDER BY g.created
        """, (current["id"], user_id, MAX_DEPTH)).fetchall()

    return {"root": current["id"], "items": [serialize(row) for row in rows]}
