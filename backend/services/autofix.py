"""Auto-fix: an optional face detail pass after an image is finished.

A job made with `autofix` gets, once it has completed and the GPU is free, ONE detail revision of its face:
SAM 3 finds the face (the Image Masker), then the normal detail pass repaints it at working resolution. The result is a
separate image (kind inpaint, `settings.auto = true`); the original is never touched.

Limits, on purpose: one pass per image and never a loop (the revision does not carry the flag); it only starts when ComfyUI
has no queued work (the worker's lease gate refuses otherwise) and retries every RETRY_SECONDS for GIVE_UP_AFTER seconds, then
gives up quietly; only jobs from the last day are looked at; no face found means nothing is made.
"""

import asyncio
import base64
import io
import json
import time

import httpx
from fastapi import HTTPException
from PIL import Image

from backend import config, state
from backend.database import connect
from backend.models import RevisionRequest
from backend.services import masker, prompt_worker, tiles
from backend.services.model_profiles import PROFILES
from backend.services.corrector import create_revision_job
from backend.services.gallery import get_source
from backend.services.gpu_manager import GPUBusyError

SCAN_WINDOW = 24 * 3600
RETRY_SECONDS = 20
GIVE_UP_AFTER = 15 * 60
MAX_IMAGES_PER_JOB = 4
CONCEPT = "face"
# What the detail pass is asked to paint when the source prompt is not a description (an Edit instruction).
NEUTRAL_PROMPT = ("A natural, detailed human face: smooth realistic skin texture, both eyes aligned and looking in the "
                  "same direction, symmetrical pupils, thick eyebrows, natural lips.")


def enabled() -> bool:
    import os
    return prompt_worker.masker_enabled() and os.environ.get("PONY_DISABLE_AUTOFIX") != "1"


def discover(now: float | None = None) -> int:
    """Queues a run for every image of a recent finished job that asked for auto-fix; returns how many were added."""
    now = time.time() if now is None else now
    added = 0
    with connect() as db:
        rows = db.execute(
            "SELECT id, images FROM generations WHERE state='completed' AND created>? "
            "AND json_extract(settings,'$.autofix')=1 AND (kind IS NULL OR kind IN ('', 'generation')) "
            "AND id NOT IN (SELECT job_id FROM autofix_runs)", (now - SCAN_WINDOW,)).fetchall()
        for row in rows:
            for image in (json.loads(row["images"] or "[]"))[:MAX_IMAGES_PER_JOB]:
                db.execute("INSERT OR IGNORE INTO autofix_runs (job_id, image, state, updated) VALUES (?,?, 'pending', ?)",
                           (row["id"], image, now))
                added += 1
    return added


def _finish(job_id: str, image: str, run_state: str, note: str = "", child_id: str | None = None) -> None:
    with connect() as db:
        db.execute("UPDATE autofix_runs SET state=?, note=?, child_id=?, updated=? WHERE job_id=? AND image=?",
                   (run_state, note, child_id, time.time(), job_id, image))


def _retry(job_id: str, image: str, reason: str) -> None:
    """Counts a failed attempt; gives up once the retry window is used up."""
    with connect() as db:
        db.execute("UPDATE autofix_runs SET attempts=attempts+1, note=?, updated=? WHERE job_id=? AND image=?",
                   (reason, time.time(), job_id, image))
        attempts = db.execute("SELECT attempts FROM autofix_runs WHERE job_id=? AND image=?", (job_id, image)).fetchone()[0]
    if attempts * RETRY_SECONDS >= GIVE_UP_AFTER:
        _finish(job_id, image, "gave_up", reason)


async def find_face(path) -> str | None:
    """The face mask (base64 PNG at the image's own size) from the Image Masker, or None when there is no face.

    Raises GPUBusyError when ComfyUI has work, httpx errors when the worker is unreachable.
    """
    encoded, input_size, native_size = await asyncio.to_thread(masker.prepare, path)
    async with (httpx.AsyncClient(base_url=prompt_worker.WORKER_URL, trust_env=False) as worker,
                httpx.AsyncClient(trust_env=False) as renderer):
        result = await prompt_worker.segment(worker, renderer, {"image_b64": encoded, "concept": CONCEPT})
    mask_png = result.get("mask_png")
    if not mask_png:
        return None
    return await asyncio.to_thread(masker.native_mask, mask_png, input_size, native_size)


def revision_settings(source: dict) -> dict:
    """Settings the face pass overrides on top of the source's.

    A generation keeps its own model and prompt (the same thing the manual Detail button does). An Edit job was made by Klein
    from an instruction, which neither describes a face nor survives a low-denoise repaint, so the pass uses a multi-step SDXL
    model with a neutral face description and drops the reference fields.
    """
    extra: dict = {"auto": True, "autofix": False}
    if source.get("edit"):
        profile = PROFILES[tiles.DEFAULT_MODEL]
        extra |= {"model": tiles.DEFAULT_MODEL, "prompt": NEUTRAL_PROMPT, "negative": profile.negative, "loras": [],
                  "clip_skip": None, "steps": profile.steps, "cfg": profile.cfg, "sampler": profile.sampler,
                  "scheduler": profile.scheduler, "edit": False, "character": None, "face": None}
    return extra


async def process(run) -> str:
    """One attempt for one image; returns the run's state afterwards (pending means: try again later)."""
    job_id, image = run["job_id"], run["image"]
    with connect() as db:
        owner = db.execute("SELECT user_id, settings FROM generations WHERE id=?", (job_id,)).fetchone()
    if not owner:
        _finish(job_id, image, "skipped", "job is gone")
        return "skipped"
    try:
        row, path = get_source(job_id, image, owner["user_id"])
    except HTTPException:
        _finish(job_id, image, "skipped", "image is gone")
        return "skipped"
    try:
        mask = await find_face(path)
    except GPUBusyError:
        _retry(job_id, image, "GPU busy")
        return "pending"
    except (httpx.HTTPError, OSError, ValueError, KeyError) as exc:
        if isinstance(exc, ValueError) and ("up to 2048" in str(exc) or "mask" in str(exc).lower()):
            _finish(job_id, image, "skipped", "too large for the Image Masker")
            return "skipped"
        _retry(job_id, image, f"worker: {str(exc)[:80]}")
        return "pending"
    if mask is None:
        _finish(job_id, image, "skipped", "no face found")
        return "skipped"
    body = RevisionRequest(image=f"/images/{path.name}", mode="inpaint", mask=mask, detail=True)
    try:
        child = create_revision_job(row, path, body, owner["user_id"],
                                    extra_settings=revision_settings(json.loads(owner["settings"])))
    except HTTPException as exc:
        if exc.status_code == 429:  # the user's revision slots are full right now
            _retry(job_id, image, "revision queue full")
            return "pending"
        _finish(job_id, image, "skipped", str(exc.detail)[:80])
        return "skipped"
    _finish(job_id, image, "done", child_id=child["id"])
    return "done"


async def tick() -> dict:
    """One pass: discover new work, then handle pending runs one at a time (stopping at the first sign of a busy GPU)."""
    added = await asyncio.to_thread(discover)
    handled = 0
    with connect() as db:
        pending = db.execute("SELECT job_id, image FROM autofix_runs WHERE state='pending' ORDER BY updated").fetchall()
    for run in pending:
        outcome = await process(run)
        handled += 1
        if outcome == "pending":
            break
    return {"discovered": added, "handled": handled}


async def worker() -> None:
    while True:
        try:
            if enabled() and state.gpu_state.get("online"):
                await tick()
        except Exception as exc:  # the loop must survive anything
            print(f"autofix tick failed: {exc}")
        await asyncio.sleep(RETRY_SECONDS)
