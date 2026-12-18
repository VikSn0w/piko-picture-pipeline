"""Paths, external endpoints and static config shared across the backend."""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_env_file(path: Path) -> None:
    """Reads KEY=VALUE lines from `.env` into os.environ. Variables already set (systemd, shell) win; `#` starts a comment."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip().removeprefix("export ").strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key:
            os.environ.setdefault(key, value)


if "pytest" not in sys.modules:  # tests must not depend on the machine's own settings
    load_env_file(Path(os.environ.get("PONY_ENV_FILE", ROOT / ".env")))

# Machine-specific values: set them in `.env` (see `.env.example`), never in code.
GPU_SSH_HOST = os.environ.get("PONY_GPU_SSH_HOST", "gpu-node")  # ssh alias of the machine that runs ComfyUI
ADMIN_USERNAME = os.environ.get("PONY_ADMIN_USERNAME", "admin")
COMFY = "http://127.0.0.1:18188"
DB = ROOT / "data" / "studio.sqlite3"
OUTPUT = ROOT / "outputs"
# Inpainting masks: private inputs, never served by the /images route.
MASKS = ROOT / "data" / "masks"
# Uploaded start-from-reference images: private inputs, served only to their owner.
REFERENCES = ROOT / "data" / "references"
UPLOADS = ROOT / "data" / "uploads"  # images given to the stand-alone upscaler, deleted when its job ends
# Deleted images wait here for TRASH_DAYS (restorable from the Gallery), then are removed for good.
TRASH = ROOT / "data" / "trash"
TRASH_DAYS = int(os.environ.get("PONY_TRASH_DAYS", "7"))
# Daily copies of the SQLite database (taken with SQLite's backup API, checked, pruned).
DB_BACKUPS = ROOT / "data" / "db-backups"
BACKUP_KEEP_DAILY = int(os.environ.get("PONY_BACKUP_DAILY", "7"))
BACKUP_KEEP_WEEKLY = int(os.environ.get("PONY_BACKUP_WEEKLY", "4"))

DB.parent.mkdir(exist_ok=True)
OUTPUT.mkdir(exist_ok=True)
MASKS.mkdir(exist_ok=True)
REFERENCES.mkdir(exist_ok=True)
UPLOADS.mkdir(exist_ok=True)
TRASH.mkdir(exist_ok=True)
DB_BACKUPS.mkdir(exist_ok=True)

MODELS = {
    "pony": "ponyDiffusionV6XL.safetensors",
    "wai": "waiIllustriousSDXL_v170.safetensors",
    # Not an SDXL checkpoint: a diffusion model file (models/diffusion_models) plus the two files below.
    "zimage": "z_image_turbo_bf16.safetensors",
    "lustify": "lustifyNSFWCheckpoint_zenithV9.safetensors",  # SDXL; v10 "Krea 2" is another architecture
    # Krea 2 Turbo finetune (12B DiT): diffusion model file plus the Qwen3-VL text encoder and VAE below.
    "lustify10": "lustify-v10-krea-turbo-int8_convrot.safetensors",
    # FLUX.2 [klein] 9B (black-forest-labs, non-commercial licence): 9B DiT, Qwen3-8B encoder, Flux 2 VAE.
    "klein": "flux-2-klein-9b.safetensors",
}
# Clip skip applied when a job does not choose one (the model card asks for 2).
CLIP_SKIP_DEFAULT: dict[str, int] = {}  # no current checkpoint needs a non-default clip skip; a job can still ask for one
ZIMAGE_TEXT_ENCODER = "qwen_3_4b.safetensors"  # models/text_encoders
ZIMAGE_VAE = "ae.safetensors"  # models/vae
# Models loaded as diffusion model + text encoder + VAE instead of one checkpoint. `shift` adds a
# ModelSamplingAuraFlow node (None: the model class already carries its own sampling shift, as Krea 2 and Flux 2 do);
# `latent` is the empty-latent node of the model family.
SEPARATE_LOADERS = {
    "zimage": {"clip": ZIMAGE_TEXT_ENCODER, "clip_type": "lumina2", "vae": ZIMAGE_VAE, "shift": 3.0,
               "latent": "EmptySD3LatentImage"},
    "lustify10": {"clip": "qwen3vl_4b_fp8_scaled.safetensors", "clip_type": "krea2",
                  "vae": "qwen_image_vae.safetensors", "shift": None, "latent": "EmptySD3LatentImage"},
    # Flux 2 has its own latent layout (128 channels) and carries its own sampling shift.
    "klein": {"clip": "qwen_3_8b_fp8mixed.safetensors", "clip_type": "flux2",
              "vae": "flux2-vae.safetensors", "shift": None, "latent": "EmptyFlux2LatentImage"},
}
SEPARATE_LOADER_MODELS = frozenset(SEPARATE_LOADERS)
