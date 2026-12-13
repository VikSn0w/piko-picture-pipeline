"""Upscale + detail: refine an enlarged image tile by tile.

RealESRGAN enlarges but cannot invent texture. The refine option runs a low-strength img2img over the
enlarged result in overlapping tiles of at most TILE px (the size the models are good at), so skin, fabric
and hair get real detail instead of smooth upscale paint. The tiles are laid out here, once, when the job is
created; the graph builder in comfyui.py only reads them from the job settings.
"""

import secrets

from fastapi import HTTPException

from backend import config
from backend.services.model_profiles import PROFILES

TILE = 1024
OVERLAP = 128
MAX_REFINE_PIXELS = 4096 * 4096      # 16 MP result: about 25 tiles
DEFAULT_MODEL = "lustify"
DEFAULT_DENOISE = 0.25
GENERIC_PROMPT = ("A sharp, high quality photograph with natural skin texture, fine hair and fabric detail, "
                  "realistic lighting and crisp focus.")
# Only multi-step SDXL checkpoints. Measured on the 4090 (Lustify v10 Turbo, 8 steps): at the low strengths a refine
# needs (0.15-0.22) it leaves reddish blotches, because 1-2 effective steps cannot clear the noise, and at 0.35 it
# repaints the person (lost an earring, doubled the freckles). The distilled models (Lustify v10, Z-Image, Klein)
# are therefore not offered here; they are for generating, and the detail pass covers faces and hands.
REFINE_MODELS = tuple(model for model in ("pony", "wai", "lustify", "cyberpony") if model in config.MODELS and model in PROFILES)
Tile = tuple[int, int, int, int, int, int]  # x, y, width, height, feather left, feather top


def _starts(length: int) -> list[int]:
    """Tile origins along one axis: evenly spread, the last one flush with the edge."""
    if length <= TILE:
        return [0]
    count = -(-(length - OVERLAP) // (TILE - OVERLAP))
    step = (length - TILE) / (count - 1)
    return [round(i * step) for i in range(count)]


def tile_grid(width: int, height: int) -> list[Tile]:
    """Row-major tiles with sizes in multiples of 8 (the VAE works on 8 px blocks).

    Only the left and top sides are feathered, and only where an earlier tile lies: a later tile fades in over
    the finished one, which gives a clean cross-fade in every overlap and no seam.
    """
    tile_w, tile_h = min(TILE, width) // 8 * 8, min(TILE, height) // 8 * 8
    xs = [min(x, width - tile_w) for x in _starts(width)] if width > TILE else [0]
    ys = [min(y, height - tile_h) for y in _starts(height)] if height > TILE else [0]
    return [(x, y, tile_w, tile_h, min(OVERLAP, x) if x else 0, min(OVERLAP, y) if y else 0)
            for y in ys for x in xs]


def refine_settings(width: int, height: int, model: str | None, source: dict | None, denoise: float | None) -> dict:
    """Everything the graph needs for the tile pass; `source` is the settings of the Gallery job being upscaled."""
    if width * height > MAX_REFINE_PIXELS:
        raise HTTPException(
            422, f"Detail refinement is limited to {MAX_REFINE_PIXELS / 1e6:.1f} MP results "
                 f"({width}x{height} is {width * height / 1e6:.1f} MP): use 2x or a smaller image")
    source = source or {}
    chosen = model or (source.get("model") if source.get("model") in REFINE_MODELS else DEFAULT_MODEL)
    if chosen not in REFINE_MODELS:
        raise HTTPException(422, f"Unknown refine model: {chosen}")
    profile = PROFILES[chosen]
    same_model = source.get("model") == chosen and source.get("prompt")
    return {
        "model": chosen,
        "prompt": source["prompt"] if same_model else GENERIC_PROMPT,
        "negative": source.get("negative", "") if same_model else profile.negative,
        "loras": source.get("loras") or [] if same_model else [],
        "clip_skip": source.get("clip_skip") if same_model else None,
        "steps": profile.steps, "cfg": profile.cfg, "sampler": profile.sampler, "scheduler": profile.scheduler,
        "denoise": denoise if denoise is not None else DEFAULT_DENOISE,
        "seed": secrets.randbelow(2147483648),
        "tiles": [list(t) for t in tile_grid(width, height)],
    }
