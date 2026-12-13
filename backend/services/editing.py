"""Photo editing with an instruction (FLUX.2 klein edit mode).

The photo is a stored reference (POST /api/references: normalised PNG within 1536x1536). An edit is a Klein
generation whose output has the photo's size and aspect, so the framing is kept and only what the instruction
asks for changes. Several variations are separate jobs with their own seeds.
"""

import secrets

from fastapi import HTTPException

from backend.models import EditRequest, Generation
from backend.services.gallery import enqueue
from backend.services.references import get_reference

MIN_SIDE, MAX_SIDE, STEP = 512, 2048, 16  # the Flux 2 VAE works on 16 px blocks


def output_size(width: int, height: int) -> tuple[int, int]:
    """The photo's size rounded to 16 px, enlarged if a side is under 512 px; 422 for extreme aspect ratios."""
    k = max(1.0, MIN_SIDE / min(width, height))
    w, h = round(width * k / STEP) * STEP, round(height * k / STEP) * STEP
    if max(w, h) > MAX_SIDE:
        raise HTTPException(422, "This photo is too narrow to edit (aspect ratio above 4:1)")
    return w, h


def create_edit_jobs(body: EditRequest, user_id: str) -> list[dict]:
    row, _ = get_reference(body.reference_id, user_id)
    width, height = output_size(row["width"], row["height"])
    first = body.seed if body.seed is not None else secrets.randbelow(2147483648)
    items = [
        Generation(model="klein", prompt=body.prompt, negative="", width=width, height=height, steps=4, cfg=1.0,
                   sampler="euler", scheduler="simple", seed=(first + i) % 2147483648, batch=1, loras=body.loras,
                   character=body.reference_id, edit=True, face=body.face_reference_id,
                   autofix=body.autofix)
        for i in range(body.variations)
    ]
    return enqueue(items, user_id)
