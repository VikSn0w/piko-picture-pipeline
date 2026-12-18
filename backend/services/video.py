"""Image to video: Wan 2.2 I2V 14B (two experts, high and low noise; with the 4-step LightX2V LoRAs, or without them in `max`) on ComfyUI, from a finished image of the Gallery.

A video is a normal job (kind "video", state machine and queue as for images). Its result is an MP4
(`{job_id}_0.mp4`) plus a still of the first frame (`{job_id}_poster.png`) that serves as thumbnail. The model runs
16 fps (optionally interpolated to 32 with RIFE) and needs 4n+1 frames; the size is a multiple of 32.
"""

import json
import math
import os
import secrets
import time
from uuid import uuid4

from fastapi import HTTPException

from backend import config
from backend.database import connect
from backend import state
from backend.models import AnimateRequest

FPS = 16  # what the model generates
CRF = 12  # H.264 quality of the saved file (the automatic setting of ComfyUI gave about 1.5 Mbit/s: visibly soft)
MAX_ACTIVE_PER_USER = 3
MIN_SIDE = 320
AREA = {"standard": 640 * 960, "high": 768 * 1152, "max": 768 * 1152}
# Sampler recipes. `split` = steps given to the high-noise expert (the low-noise one does the rest).
# The 4-step recipe is the LightX2V one of the ComfyUI template; the 20-step one follows the official Wan 2.2 values
# (CFG 3.5, shift 5, switch at about 36% of the steps), run without the LoRAs.
RECIPES = {
    "fast": {"lora": True, "steps": 4, "split": 2, "cfg": 1.0, "shift": 5.0},
    "max": {"lora": False, "steps": 20, "split": 7, "cfg": 3.5, "shift": 5.0},
}
SAMPLER = "euler"
SCHEDULER = "simple"
UNET_HIGH = "wan2.2_i2v_high_noise_14B_fp8_scaled.safetensors"
UNET_LOW = "wan2.2_i2v_low_noise_14B_fp8_scaled.safetensors"
LORA_HIGH = "wan2.2_i2v_lightx2v_4steps_lora_v1_high_noise.safetensors"
LORA_LOW = "wan2.2_i2v_lightx2v_4steps_lora_v1_low_noise.safetensors"
CLIP = "umt5_xxl_fp8_e4m3fn_scaled.safetensors"
VAE = "wan_2.1_vae.safetensors"
INTERP_MODEL = "rife_v4.25.safetensors"  # models/frame_interpolation
MODEL_ID = "wan22"
NEGATIVE = ("static, blurry, overexposed, low quality, jpeg artifacts, deformed, extra fingers, bad hands, "
            "distorted face, subtitles, watermark")
DEFAULT_MOTION = "Natural, subtle motion; the camera stays steady."


def enabled() -> bool:
    return os.environ.get("PONY_ENABLE_VIDEO") == "1"


def frames(seconds: int) -> int:
    """Frames the model generates: 4n+1 for every whole number of seconds at 16 fps."""
    return seconds * FPS + 1


def delivered_frames(generated: int, smooth: bool) -> int:
    return generated * 2 - 1 if smooth else generated  # interpolation adds one frame between each pair


async def interpolation_available() -> bool:
    """Whether ComfyUI lists the RIFE file (the node itself is part of ComfyUI)."""
    import httpx
    try:
        async with httpx.AsyncClient(timeout=5, trust_env=False) as client:
            r = await client.get(config.COMFY + "/object_info/FrameInterpolationModelLoader")
            r.raise_for_status()
            return INTERP_MODEL in r.json()["FrameInterpolationModelLoader"]["input"]["required"]["model_name"][1]["options"]
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
        return False


def video_size(width: int, height: int, quality: str) -> tuple[int, int]:
    """The source's aspect ratio at about AREA[quality] pixels, sides multiple of 32 and at least MIN_SIDE."""
    scale = math.sqrt(AREA[quality] / (width * height))
    w = max(MIN_SIDE, round(width * scale / 32) * 32)
    h = max(MIN_SIDE, round(height * scale / 32) * 32)
    while w * h > AREA["high"] * 1.05:  # an extreme ratio, pushed up by the minimum side
        if w >= h:
            w -= 32
        else:
            h -= 32
    return w, h


def motion_prompt(source_settings: dict, requested: str | None) -> str:
    """The user's description of the movement; without one, the picture's own prompt plus a gentle default."""
    if requested:
        return requested.strip()
    described = str(source_settings.get("prompt") or "").strip() if not source_settings.get("edit") else ""
    return f"{described} {DEFAULT_MOTION}".strip()


def create_video_job(row, path, body: AnimateRequest, user_id: str) -> dict:
    from PIL import Image

    with Image.open(path) as image:
        width, height = image.size
    w, h = video_size(width, height, body.quality)
    first = body.seed if body.seed is not None else secrets.randbelow(2147483648)
    source = json.loads(row["settings"])
    recipe = RECIPES["max" if body.quality == "max" else "fast"]
    generated = frames(body.seconds)
    out_fps = FPS * 2 if body.smooth else FPS
    prompt = motion_prompt(source, body.prompt)
    new_ids, seeds = [], []
    with connect() as db:
        active = db.execute(
            f"SELECT COUNT(*) FROM generations WHERE user_id=? AND kind='video' AND state IN ({','.join('?' for _ in state.ACTIVE)})",
            (user_id, *state.ACTIVE)).fetchone()[0]
        if active + body.variations > MAX_ACTIVE_PER_USER:
            raise HTTPException(429, f"At most {MAX_ACTIVE_PER_USER} videos can be queued at once ({active} waiting)")
        for i in range(body.variations):
            seed = (first + i) % 2147483648
            settings = {
                "model": MODEL_ID, "prompt": prompt, "negative": NEGATIVE, "width": w, "height": h,
                "steps": recipe["steps"], "split": recipe["split"], "cfg": recipe["cfg"], "shift": recipe["shift"],
                "lora": recipe["lora"], "sampler": SAMPLER, "scheduler": SCHEDULER, "seed": seed, "batch": 1,
                "seconds": body.seconds, "fps": out_fps, "frames": delivered_frames(generated, body.smooth),
                "generated_frames": generated, "smooth": body.smooth, "crf": CRF, "quality": body.quality,
            }
            new_id = str(uuid4())
            db.execute("""
                INSERT INTO generations (id, created, settings, state, kind, source_image, parent_job_id, user_id)
                VALUES (?, ?, ?, 'waiting', 'video', ?, ?, ?)
            """, (new_id, time.time() + i * 0.001, json.dumps(settings), path.name, row["id"], user_id))
            new_ids.append(new_id)
            seeds.append(seed)
    return {"id": new_ids[0], "seed": seeds[0], "width": w, "height": h, "frames": delivered_frames(generated, body.smooth),
            "jobs": [{"id": i, "seed": s} for i, s in zip(new_ids, seeds)]}


def poster_path(video_path):
    """The still that stands for a video (first frame), next to the video file."""
    return video_path.with_name(video_path.name.rsplit("_", 1)[0] + "_poster.png")
