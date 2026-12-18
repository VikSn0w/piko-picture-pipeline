"""HTTP + WebSocket routes for generation, queue status and gallery."""

import asyncio
import json
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect

from backend import state
from backend.auth import current_user, require_csrf, ws_current_user
from backend.models import AnimateRequest, EditRequest, Generation, PromptBatch, RevisionRequest, UpscaleRequest, UpscaleUpload, GalleryUpdate, GalleryBulk
from backend.services import loras
from backend.services.tags import collections, parse_tag_list
from backend.services.corrector import create_revision_job, revision_tree
from backend.services.uploads import create_upscale_upload
from backend.services import video
from backend.services.editing import create_edit_jobs
from backend.services.gallery import (
    enqueue, snapshot, history, get_source, create_upscale_job,
    apply_gallery_update, batch_progress
)

router = APIRouter(prefix="/api")


@router.post("/generate", dependencies=[Depends(require_csrf)])
async def generate(settings: Generation, user: dict = Depends(current_user)):
    await loras.validate([settings])
    return enqueue([settings], user["id"])[0]


@router.get("/loras")
async def list_loras(user: dict = Depends(current_user)):
    return {"loras": await loras.available()}


@router.post("/generate/batch", dependencies=[Depends(require_csrf)])
async def generate_batch(batch: PromptBatch, user: dict = Depends(current_user)):
    await loras.validate(batch.jobs)
    jobs = enqueue(batch.jobs, user["id"])
    return {"count": len(jobs), "jobs": jobs}


@router.get("/generations")
async def generations(user: dict = Depends(current_user)):
    return snapshot(user["id"])


@router.get("/generations/history")
async def generations_history(
    limit: int = 50, offset: int = 0, q: str | None = Query(None, max_length=200),
    tags: str | None = None, exclude: str | None = None,
    visibility: str = Query("all", pattern="^(visible|hidden|all)$"),
    rating: int | None = Query(None, ge=0, le=5),
    sort: str = Query("newest", pattern="^(newest|oldest|rating|duration)$"),
    user: dict = Depends(current_user)
):
    try:
        return history(user["id"], limit, offset, q, parse_tag_list(tags), parse_tag_list(exclude),
                       visibility, rating, sort)
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid tag list")


@router.get("/gallery/collections")
async def gallery_collections(user: dict = Depends(current_user)):
    """The automatic collections: every tag in use with its image and job counts."""
    return {"collections": collections(user["id"])}


@router.post("/edit", dependencies=[Depends(require_csrf)])
async def edit_photo(body: EditRequest, user: dict = Depends(current_user)):
    """Change a stored photo with an instruction; one job per variation."""
    return create_edit_jobs(body, user["id"])


@router.post("/upscale", dependencies=[Depends(require_csrf)])
async def upscale_upload(body: UpscaleUpload, user: dict = Depends(current_user)):
    return create_upscale_upload(body, user["id"])


@router.post("/generations/{job_id}/upscale", dependencies=[Depends(require_csrf)])
async def upscale(job_id: UUID, body: UpscaleRequest, user: dict = Depends(current_user)):
    row, path = get_source(job_id, body.image, user["id"])
    refine = (body.refine_model, body.refine_strength) if body.refine else None
    new_id = create_upscale_job(row, path, body.scale, user["id"], refine)
    return {"id": new_id}


@router.post("/generations/{job_id}/revise", dependencies=[Depends(require_csrf)])
async def revise(job_id: UUID, body: RevisionRequest, user: dict = Depends(current_user)):
    """Queue an img2img or inpaint revision; the source image is never modified."""
    row, path = get_source(job_id, body.image, user["id"])
    return create_revision_job(row, path, body, user["id"])


@router.post("/generations/{job_id}/animate", dependencies=[Depends(require_csrf)])
async def animate(job_id: UUID, body: AnimateRequest, user: dict = Depends(current_user)):
    """Queue an image-to-video job from a finished still image; the source image is never modified."""
    if not video.enabled():
        raise HTTPException(404, "Video generation disabled")
    if body.smooth and not await video.interpolation_available():
        raise HTTPException(422, "Smooth motion is not available: the interpolation model is missing on the GPU machine")
    row, path = get_source(job_id, body.image, user["id"])
    return video.create_video_job(row, path, body, user["id"])


@router.get("/generations/{job_id}/revisions")
async def revisions(job_id: UUID, user: dict = Depends(current_user)):
    return revision_tree(str(job_id), user["id"])


@router.post("/generations/{job_id}/gallery", dependencies=[Depends(require_csrf)])
async def update_gallery(job_id: UUID, body: GalleryUpdate, user: dict = Depends(current_user)):
    row, path = get_source(job_id, body.image, user["id"], still=False)
    apply_gallery_update(job_id, body.image, body.rating, body.note, body.hidden, body.delete, path)
    return {"ok": True, "deleted": body.delete}


@router.post("/gallery/bulk", dependencies=[Depends(require_csrf)])
async def update_gallery_bulk(body: GalleryBulk, user: dict = Depends(current_user)):
    """Apply one action to up to 100 images. Each image is handled on its own (ownership, active
    dependants, missing files): the answer lists what was done and what failed and why."""
    done, failed = [], []
    for ref in body.items:
        entry = {"job_id": str(ref.job_id), "image": ref.image}
        try:
            _row, path = get_source(ref.job_id, ref.image, user["id"], still=False)
            apply_gallery_update(ref.job_id, ref.image, None, None,
                                 {"hide": True, "show": False}.get(body.action), body.action == "delete", path)
            done.append(entry)
        except HTTPException as exc:
            failed.append({**entry, "error": exc.detail})
    return {"action": body.action, "done": done, "failed": failed}


@router.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    user = await ws_current_user(ws)
    if not user:
        await ws.close(code=4401)
        return

    await ws.accept()
    previous = None

    try:
        while True:
            payload = {
                "type": "snapshot",
                "jobs": snapshot(user["id"]),
                # Looked up through the module each tick: gpu_state is
                # reassigned wholesale by telemetry_worker, so a plain
                # `from backend.state import gpu_state` would freeze a
                # stale reference from import time.
                "gpu": state.gpu_state,
                "batch_progress": batch_progress(user["id"])
            }

            encoded = json.dumps(payload)

            if encoded != previous:
                await ws.send_text(encoded)
                previous = encoded

            try:
                message = await asyncio.wait_for(ws.receive(), timeout=1)
                if message["type"] == "websocket.disconnect":
                    break
            except asyncio.TimeoutError:
                pass

    except (WebSocketDisconnect, RuntimeError, OSError):
        pass
