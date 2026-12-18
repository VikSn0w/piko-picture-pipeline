"""ComfyUI integration: workflow graphs, dispatch/collect loop, telemetry.

queue_worker() owns the single global queue: it is intentionally not
per-user, the GPU is a shared resource and jobs run one at a time
regardless of who submitted them (see ARCHITECTURE.md).
"""

import asyncio
import json
import time
from uuid import UUID

import httpx
import websockets

from backend import config, state
from backend.database import connect
from backend.models import Generation
from backend.services import prompt_worker
from backend.services.gallery import update_job
from backend.services.gpu_manager import gpu_manager
from backend.services.references import reference_path
from backend.services.thumbnails import ThumbnailPrewarmer


def loaders(model: str, prompt: str, negative: str, loras=(), clip_skip: int | None = None) -> tuple[dict, list, list]:
    """Nodes "1" (model source), "2" (positive) and "3" (negative) plus the MODEL and VAE references.

    SDXL checkpoints are one CheckpointLoaderSimple. Z-Image-Turbo loads its diffusion model, Qwen3-4B text
    encoder and VAE separately; it runs at cfg 1, where the negative is ignored, so a zeroed copy of the
    positive conditioning stands in for it (the layout of ComfyUI's own Z-Image workflow).

    LoRAs are chained after the loader (nodes "30"+), then clip skip 2 (SDXL only, node "19"), then the encoders.
    """
    separate = config.SEPARATE_LOADERS.get(model)
    if separate:
        nodes = {
            "1": {"class_type": "UNETLoader", "inputs": {"unet_name": config.MODELS[model], "weight_dtype": "default"}},
            "20": {"class_type": "CLIPLoader",
                   "inputs": {"clip_name": separate["clip"], "type": separate["clip_type"], "device": "default"}},
            "21": {"class_type": "VAELoader", "inputs": {"vae_name": separate["vae"]}},
        }
        model_ref, clip_ref, vae_ref = ["1", 0], ["20", 0], ["21", 0]
    else:
        nodes = {"1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": config.MODELS[model]}}}
        model_ref, clip_ref, vae_ref = ["1", 0], ["1", 1], ["1", 2]

    for index, lora in enumerate(loras):
        name, weight = (lora["name"], lora["weight"]) if isinstance(lora, dict) else (lora.name, lora.weight)
        node = str(30 + index)
        nodes[node] = {"class_type": "LoraLoader", "inputs": {
            "model": model_ref, "clip": clip_ref, "lora_name": name,
            "strength_model": weight, "strength_clip": weight}}
        model_ref, clip_ref = [node, 0], [node, 1]

    if separate:
        if separate["shift"] is not None:
            nodes["22"] = {"class_type": "ModelSamplingAuraFlow",
                           "inputs": {"model": model_ref, "shift": separate["shift"]}}
            model_ref = ["22", 0]
        nodes["2"] = {"class_type": "CLIPTextEncode", "inputs": {"clip": clip_ref, "text": prompt}}
        nodes["3"] = {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["2", 0]}}
        return nodes, model_ref, vae_ref

    if (clip_skip or config.CLIP_SKIP_DEFAULT.get(model, 1)) == 2:
        nodes["19"] = {"class_type": "CLIPSetLastLayer", "inputs": {"clip": clip_ref, "stop_at_clip_layer": -2}}
        clip_ref = ["19", 0]
    nodes["2"] = {"class_type": "CLIPTextEncode", "inputs": {"clip": clip_ref, "text": prompt}}
    nodes["3"] = {"class_type": "CLIPTextEncode", "inputs": {"clip": clip_ref, "text": negative}}
    return nodes, model_ref, vae_ref


def workflow(s, reference: str | None = None, face_reference: str | None = None):
    """Text-to-image graph. `reference`: name of the uploaded character image (Klein edit reference)."""
    nodes, model_ref, vae_ref = loaders(s.model, s.prompt, s.negative, s.loras, s.clip_skip)
    # The latent layout differs per family: SDXL 4 channels, Z-Image / Krea 2 16, Flux 2 128.
    latent = config.SEPARATE_LOADERS[s.model]["latent"] if s.model in config.SEPARATE_LOADERS else "EmptyLatentImage"
    sampler = {
        "model": model_ref, "positive": ["2", 0], "negative": ["3", 0],
        "seed": s.seed, "steps": s.steps, "cfg": s.cfg,
        "sampler_name": s.sampler, "scheduler": s.scheduler,
    }
    graph = nodes | {
        "4": {"class_type": latent, "inputs": {"width": s.width, "height": s.height, "batch_size": s.batch}},
        "5": {"class_type": "KSampler", "inputs": sampler | {"latent_image": ["4", 0], "denoise": 1.0}},
    }
    if reference:
        # Edit-model reference (FLUX.2 klein): the image becomes part of the positive conditioning. About 1 MP keeps
        # the reference tokens (and the time per image) in check; the negative stays the plain zeroed prompt.
        graph |= {
            "40": {"class_type": "LoadImage", "inputs": {"image": reference}},
            "41": {"class_type": "ImageScaleToTotalPixels",
                   "inputs": {"image": ["40", 0], "upscale_method": "lanczos",
                              "megapixels": round(s.width * s.height / 1e6, 3) if s.edit else 1.0,
                              "resolution_steps": 16}},  # required by this ComfyUI; 16 = the Flux 2 VAE block
            "42": {"class_type": "VAEEncode", "inputs": {"pixels": ["41", 0], "vae": vae_ref}},
            "43": {"class_type": "ReferenceLatent", "inputs": {"conditioning": ["2", 0], "latent": ["42", 0]}},
        }
        graph["5"]["inputs"]["positive"] = ["43", 0]
        if face_reference:  # second reference: a close-up of the face to keep (chained after the photo)
            graph |= {
                "44": {"class_type": "LoadImage", "inputs": {"image": face_reference}},
                "45": {"class_type": "ImageScaleToTotalPixels", "inputs": {
                    "image": ["44", 0], "upscale_method": "lanczos", "megapixels": 0.6, "resolution_steps": 16}},
                "46": {"class_type": "VAEEncode", "inputs": {"pixels": ["45", 0], "vae": vae_ref}},
                "47": {"class_type": "ReferenceLatent", "inputs": {"conditioning": ["43", 0], "latent": ["46", 0]}},
            }
            graph["5"]["inputs"]["positive"] = ["47", 0]
    decoded = ["5", 0]
    if s.hires:
        graph["8"] = {"class_type": "LatentUpscaleBy",
                      "inputs": {"samples": ["5", 0], "upscale_method": "bislerp", "scale_by": s.hires.scale}}
        graph["81"] = {"class_type": "KSampler",
                       "inputs": sampler | {"latent_image": ["8", 0], "denoise": s.hires.denoise}}
        decoded = ["81", 0]
    graph["6"] = {"class_type": "VAEDecode", "inputs": {"samples": decoded, "vae": vae_ref}}
    graph["7"] = {"class_type": "SaveImage", "inputs": {"images": ["6", 0], "filename_prefix": "PonyStudio"}}
    return graph


async def upload_input(client, path, name, content_type="image/png"):
    """Upload a local file to ComfyUI's input folder; returns the name LoadImage expects."""
    with path.open("rb") as f:
        response = await client.post(
            config.COMFY + "/upload/image",
            files={"image": (name, f, content_type)},
            data={"type": "input", "overwrite": "true"}
        )

    response.raise_for_status()
    uploaded = response.json()

    name = uploaded["name"]
    if uploaded.get("subfolder"):
        name = uploaded["subfolder"] + "/" + name
    return name


def _source_path(row):
    source = row["source_image"]
    if source.startswith("ref:"):  # uploaded reference: a private input, not an output
        directory, name = config.REFERENCES, f"{source.removeprefix('ref:')}.png"
    elif source.startswith("up:"):  # image given to the stand-alone upscaler
        directory, name = config.UPLOADS, f"{source.removeprefix('up:')}.png"
    else:
        directory, name = config.OUTPUT, source
    path = (directory / name).resolve()

    if path.parent != directory.resolve() or not path.is_file():
        raise ValueError("Source image unavailable")
    return path


async def upscale_workflow(client, row):
    name = await upload_input(client, _source_path(row), f"studio_{row['id']}.png")

    graph = {
        "1": {"class_type": "LoadImage", "inputs": {"image": name}},
        "2": {
            "class_type": "UpscaleModelLoader",
            "inputs": {"model_name": "RealESRGAN_x4plus.pth"}
        },
        "3": {
            "class_type": "ImageUpscaleWithModel",
            "inputs": {"upscale_model": ["2", 0], "image": ["1", 0]}
        }
    }

    final_node = "3"
    settings = json.loads(row["settings"])

    if row["scale"] == 2:
        graph["4"] = {
            "class_type": "ImageScale",
            "inputs": {
                "image": ["3", 0],
                "upscale_method": "lanczos",
                "width": settings["width"],
                "height": settings["height"],
                "crop": "disabled"
            }
        }

        final_node = "4"

    final = [final_node, 0]
    if settings.get("refine"):
        final = _refine_graph(graph, final, settings["refine"])

    graph["7"] = {
        "class_type": "SaveImage",
        "inputs": {"images": final, "filename_prefix": "StudioUpscale"}
    }

    return graph


def _namespaced(nodes: dict, prefix: str) -> dict:
    """Copy of a node dict with every id (and every reference between its nodes) prefixed."""
    def fix(value):
        if isinstance(value, list) and len(value) == 2 and isinstance(value[0], str) and value[0] in nodes:
            return [prefix + value[0], value[1]]
        return value
    return {prefix + key: {**node, "inputs": {name: fix(v) for name, v in node["inputs"].items()}}
            for key, node in nodes.items()}


def _refine_graph(graph: dict, current: list, r: dict) -> list:
    """Low-strength img2img over the enlarged image, tile by tile; returns the reference of the final image.

    Tiles come from services.tiles.tile_grid. Each tile is pasted through a mask that fades in over its left and
    top overlap, so the part already refined by the previous tile is cross-faded and no seam is left.
    """
    nodes, model_ref, vae_ref = loaders(r["model"], r["prompt"], r["negative"], r.get("loras") or (), r.get("clip_skip"))
    graph.update(_namespaced(nodes, "r_"))
    model_ref, vae_ref = ["r_" + model_ref[0], model_ref[1]], ["r_" + vae_ref[0], vae_ref[1]]
    for i, (x, y, w, h, fade_left, fade_top) in enumerate(r["tiles"]):
        p = f"t{i}_"
        graph |= {
            p + "crop": {"class_type": "ImageCrop", "inputs": {"image": current, "width": w, "height": h, "x": x, "y": y}},
            p + "enc": {"class_type": "VAEEncode", "inputs": {"pixels": [p + "crop", 0], "vae": vae_ref}},
            p + "sample": {"class_type": "KSampler", "inputs": {
                "model": model_ref, "positive": ["r_2", 0], "negative": ["r_3", 0], "latent_image": [p + "enc", 0],
                "seed": r["seed"], "steps": r["steps"], "cfg": r["cfg"], "sampler_name": r["sampler"],
                "scheduler": r["scheduler"], "denoise": r["denoise"]}},
            p + "dec": {"class_type": "VAEDecode", "inputs": {"samples": [p + "sample", 0], "vae": vae_ref}},
            p + "solid": {"class_type": "SolidMask", "inputs": {"value": 1.0, "width": w, "height": h}},
        }
        paste_mask = [p + "solid", 0]
        if fade_left or fade_top:
            graph[p + "fade"] = {"class_type": "FeatherMask", "inputs": {
                "mask": paste_mask, "left": fade_left, "top": fade_top, "right": 0, "bottom": 0}}
            paste_mask = [p + "fade", 0]
        graph[p + "paste"] = {"class_type": "ImageCompositeMasked", "inputs": {
            "destination": current, "source": [p + "dec", 0], "x": x, "y": y, "resize_source": False, "mask": paste_mask}}
        current = [p + "paste", 0]
    return current


def revision_workflow(s: dict, source: str, mask: str | None):
    """img2img (mask None) or inpaint graph over an uploaded source image.

    Inpaint keeps the original pixels outside the mask: the decoded result is
    composited onto the untouched source through a feathered copy of the mask,
    so only the masked area (plus the feather band) can change.
    """
    nodes, model_ref, vae_ref = loaders(
        s["model"], s["prompt"], s.get("negative", ""), s.get("loras") or (), s.get("clip_skip"))
    graph = nodes | {
        "10": {"class_type": "LoadImage", "inputs": {"image": source}},
        "11": {"class_type": "VAEEncode", "inputs": {"pixels": ["10", 0], "vae": vae_ref}},
        "5": {
            "class_type": "KSampler",
            "inputs": {
                "model": model_ref, "positive": ["2", 0], "negative": ["3", 0], "latent_image": ["11", 0],
                "seed": s["seed"], "steps": s["steps"], "cfg": s["cfg"],
                "sampler_name": s["sampler"], "scheduler": s["scheduler"], "denoise": s["denoise"],
            },
        },
        "6": {"class_type": "VAEDecode", "inputs": {"samples": ["5", 0], "vae": vae_ref}},
        "7": {"class_type": "SaveImage", "inputs": {"images": ["6", 0], "filename_prefix": "StudioRevision"}},
    }
    if mask is None:
        return graph

    feather = s.get("mask_feather", 8)
    if s.get("detail_boxes"):
        return _detail_graph(graph, s, model_ref, vae_ref, source, mask)
    graph["12"] = {"class_type": "LoadImageMask", "inputs": {"image": mask, "channel": "red"}}
    # The repainted latent area covers the mask plus the feather band, so the
    # soft composite edge never blends in stale, un-denoised pixels.
    graph["13"] = {"class_type": "GrowMask",
                   "inputs": {"mask": ["12", 0], "expand": s.get("mask_grow", 8) + feather, "tapered_corners": True}}
    graph["14"] = {"class_type": "SetLatentNoiseMask", "inputs": {"samples": ["11", 0], "mask": ["13", 0]}}
    graph["5"]["inputs"]["latent_image"] = ["14", 0]
    composite_mask = ["12", 0]
    if feather:
        # ComfyUI ImageBlur limits: blur_radius 1..31, sigma 0.1..10.
        graph["15"] = {"class_type": "ImageBlur",
                       "inputs": {"image": ["12", 0], "blur_radius": feather,
                                  "sigma": min(10.0, max(0.1, feather / 2))}}
        composite_mask = ["15", 0]
    graph["16"] = {
        "class_type": "ImageCompositeMasked",
        "inputs": {"destination": ["10", 0], "source": ["6", 0], "x": 0, "y": 0,
                   "resize_source": False, "mask": composite_mask},
    }
    graph["7"]["inputs"]["images"] = ["16", 0]
    return graph


def _detail_graph(graph: dict, s: dict, model_ref, vae_ref, source: str, mask: str) -> dict:
    """Detail pass: for each box, crop, repaint at working resolution, scale back and paste through the mask.

    Boxes are chained (each pastes onto the result of the previous one), core nodes only.
    """
    from backend.services.detail import working_size

    feather, grow = s.get("mask_feather", 8), s.get("mask_grow", 8)
    for unused in ("5", "6", "11"):  # the whole-image sampler of the plain graph is not part of this one
        graph.pop(unused)
    graph["12"] = {"class_type": "LoadImageMask", "inputs": {"image": mask, "channel": "red"}}
    current = ["10", 0]
    for i, (x, y, w, h) in enumerate(s["detail_boxes"]):
        tw, th = working_size((x, y, w, h))
        p = f"d{i}_"
        factor = tw / w
        graph |= {
            p + "crop": {"class_type": "ImageCrop", "inputs": {"image": current, "width": w, "height": h, "x": x, "y": y}},
            p + "up": {"class_type": "ImageScale", "inputs": {
                "image": [p + "crop", 0], "upscale_method": "lanczos", "width": tw, "height": th, "crop": "disabled"}},
            p + "enc": {"class_type": "VAEEncode", "inputs": {"pixels": [p + "up", 0], "vae": vae_ref}},
            p + "mask": {"class_type": "CropMask", "inputs": {"mask": ["12", 0], "x": x, "y": y, "width": w, "height": h}},
            p + "mask_img": {"class_type": "MaskToImage", "inputs": {"mask": [p + "mask", 0]}},
            p + "mask_up": {"class_type": "ImageScale", "inputs": {
                "image": [p + "mask_img", 0], "upscale_method": "bilinear", "width": tw, "height": th, "crop": "disabled"}},
            p + "mask_big": {"class_type": "ImageToMask", "inputs": {"image": [p + "mask_up", 0], "channel": "red"}},
            p + "grow": {"class_type": "GrowMask", "inputs": {
                "mask": [p + "mask_big", 0], "expand": round((grow + feather) * factor), "tapered_corners": True}},
            p + "noise": {"class_type": "SetLatentNoiseMask", "inputs": {"samples": [p + "enc", 0], "mask": [p + "grow", 0]}},
            p + "sample": {"class_type": "KSampler", "inputs": {
                "model": model_ref, "positive": ["2", 0], "negative": ["3", 0], "latent_image": [p + "noise", 0],
                "seed": s["seed"], "steps": s["steps"], "cfg": s["cfg"], "sampler_name": s["sampler"],
                "scheduler": s["scheduler"], "denoise": s["denoise"]}},
            p + "dec": {"class_type": "VAEDecode", "inputs": {"samples": [p + "sample", 0], "vae": vae_ref}},
            p + "down": {"class_type": "ImageScale", "inputs": {
                "image": [p + "dec", 0], "upscale_method": "lanczos", "width": w, "height": h, "crop": "disabled"}},
        }
        paste_mask = [p + "mask", 0]
        if feather:
            graph[p + "soft"] = {"class_type": "ImageBlur", "inputs": {
                "image": [p + "mask_img", 0], "blur_radius": feather, "sigma": min(10.0, max(0.1, feather / 2))}}
            graph[p + "soft_mask"] = {"class_type": "ImageToMask", "inputs": {"image": [p + "soft", 0], "channel": "red"}}
            paste_mask = [p + "soft_mask", 0]
        graph[p + "paste"] = {"class_type": "ImageCompositeMasked", "inputs": {
            "destination": current, "source": [p + "down", 0], "x": x, "y": y, "resize_source": False, "mask": paste_mask}}
        current = [p + "paste", 0]
    graph["7"]["inputs"]["images"] = current
    return graph


async def build_video(client, row):
    """Wan 2.2 14B image to video, two experts (high noise, then low noise), with the 4-step LoRAs unless the job is `max`.
    Optional RIFE interpolation before the file is encoded. Node 7 is the video (as node 7 is the image of the other
    graphs), node 8 the first-frame still."""
    from backend.services import video

    s = json.loads(row["settings"])
    source = await upload_input(client, _source_path(row), f"studio_{row['id']}.png")
    lora = s.get("lora", True)  # jobs made before the max quality always had the LoRAs
    steps, split = s["steps"], s.get("split", 2)
    length = s.get("generated_frames", s["frames"])
    graph = {
        "20": {"class_type": "UNETLoader", "inputs": {"unet_name": video.UNET_HIGH, "weight_dtype": "default"}},
        "21": {"class_type": "UNETLoader", "inputs": {"unet_name": video.UNET_LOW, "weight_dtype": "default"}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": video.CLIP, "type": "wan", "device": "default"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": video.VAE}},
        "24": {"class_type": "ModelSamplingSD3", "inputs": {"model": ["20", 0], "shift": s.get("shift", video.RECIPES["fast"]["shift"])}},
        "25": {"class_type": "ModelSamplingSD3", "inputs": {"model": ["21", 0], "shift": s.get("shift", video.RECIPES["fast"]["shift"])}},
        "4": {"class_type": "LoadImage", "inputs": {"image": source}},
        "5": {"class_type": "CLIPTextEncode", "inputs": {"text": s["prompt"], "clip": ["2", 0]}},
        "6": {"class_type": "CLIPTextEncode", "inputs": {"text": s["negative"], "clip": ["2", 0]}},
        "10": {"class_type": "WanImageToVideo", "inputs": {
            "positive": ["5", 0], "negative": ["6", 0], "vae": ["3", 0], "width": s["width"], "height": s["height"],
            "length": length, "batch_size": 1, "start_image": ["4", 0]}},
        "11": {"class_type": "KSamplerAdvanced", "inputs": {
            "model": ["24", 0], "add_noise": "enable", "noise_seed": s["seed"], "steps": steps, "cfg": s["cfg"],
            "sampler_name": s["sampler"], "scheduler": s["scheduler"], "positive": ["10", 0], "negative": ["10", 1],
            "latent_image": ["10", 2], "start_at_step": 0, "end_at_step": split, "return_with_leftover_noise": "enable"}},
        "26": {"class_type": "KSamplerAdvanced", "inputs": {
            "model": ["25", 0], "add_noise": "disable", "noise_seed": 0, "steps": steps, "cfg": s["cfg"],
            "sampler_name": s["sampler"], "scheduler": s["scheduler"], "positive": ["10", 0], "negative": ["10", 1],
            "latent_image": ["11", 0], "start_at_step": split, "end_at_step": 10000, "return_with_leftover_noise": "disable"}},
        "12": {"class_type": "VAEDecode", "inputs": {"samples": ["26", 0], "vae": ["3", 0]}},
        "14": {"class_type": "ImageFromBatch", "inputs": {"image": ["12", 0], "batch_index": 0, "length": 1}},
        "8": {"class_type": "SaveImage", "inputs": {"images": ["14", 0], "filename_prefix": "video/PonyStudio_poster"}},
    }
    if lora:
        graph["22"] = {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["20", 0], "lora_name": video.LORA_HIGH, "strength_model": 1.0}}
        graph["23"] = {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["21", 0], "lora_name": video.LORA_LOW, "strength_model": 1.0}}
        graph["24"]["inputs"]["model"] = ["22", 0]
        graph["25"]["inputs"]["model"] = ["23", 0]
    frames_from = ["12", 0]
    if s.get("smooth"):
        graph["30"] = {"class_type": "FrameInterpolationModelLoader", "inputs": {"model_name": video.INTERP_MODEL}}
        graph["31"] = {"class_type": "FrameInterpolate", "inputs": {"interp_model": ["30", 0], "images": ["12", 0], "multiplier": 2}}
        frames_from = ["31", 0]
    graph["13"] = {"class_type": "CreateVideo", "inputs": {"images": frames_from, "fps": float(s["fps"])}}
    graph["7"] = {"class_type": "SaveVideo", "inputs": {
        "video": ["13", 0], "filename_prefix": "video/PonyStudio", "format": "mp4", "format.codec": "h264",
        "format.codec.encoding": "re-encode", "format.codec.encoding.crf": float(s.get("crf", video.CRF))}}
    return graph


async def build_revision(client, row):
    settings = json.loads(row["settings"])
    source = await upload_input(client, _source_path(row), f"studio_{row['id']}.png")
    mask = None
    if row["kind"] == "inpaint":
        mask_path = (config.MASKS / (row["mask_image"] or "")).resolve()
        if mask_path.parent != config.MASKS.resolve() or not mask_path.is_file():
            raise ValueError("Mask unavailable")
        mask = await upload_input(client, mask_path, f"studio_{row['id']}_mask.png")
    return revision_workflow(settings, source, mask)


async def dispatch(client, row):
    job_id = row["id"]

    if row["kind"] in ("upscale", "img2img", "inpaint", "video"):
        build = {"upscale": upscale_workflow, "video": build_video}.get(row["kind"], build_revision)
        try:
            graph = await build(client, row)
        except httpx.HTTPStatusError as exc:
            if 400 <= exc.response.status_code < 500:
                update_job(job_id, "failed", error=exc.response.text[:500])
                return
            raise
        except (OSError, ValueError, KeyError) as exc:
            update_job(job_id, "failed", error=str(exc))
            return
    else:
        settings = Generation.model_validate_json(row["settings"])
        reference = None
        if settings.character is not None:
            try:
                reference = await upload_input(client, reference_path(str(settings.character)), f"studio_{job_id}_character.png")
            except (OSError, ValueError, httpx.HTTPStatusError) as exc:
                update_job(job_id, "failed", error=f"Character reference unavailable: {str(exc)[:200]}")
                return
        face_reference = None
        if reference and settings.face is not None:
            try:
                face_reference = await upload_input(client, reference_path(str(settings.face)), f"studio_{job_id}_face.png")
            except (OSError, ValueError, httpx.HTTPStatusError) as exc:
                update_job(job_id, "failed", error=f"Face reference unavailable: {str(exc)[:200]}")
                return
        graph = workflow(settings, reference, face_reference)

    graph["7"]["inputs"]["filename_prefix"] = "PonyStudio_" + job_id

    update_job(job_id, "dispatching")

    try:
        response = await client.post(
            config.COMFY + "/prompt",
            json={"prompt": graph, "client_id": "pony-studio"}
        )
        response.raise_for_status()
        remote_id = str(UUID(response.json()["prompt_id"]))

        with connect() as db:
            db.execute("""
                UPDATE generations
                SET remote_id=?, state='queued', error=NULL
                WHERE id=?
            """, (remote_id, job_id))

    except httpx.HTTPStatusError as exc:
        new_state = "failed" if 400 <= exc.response.status_code < 500 else "uncertain"
        update_job(job_id, new_state, error=exc.response.text[:1000])

    except Exception as exc:
        # Never blindly retry an ambiguous submission.
        update_job(job_id, "uncertain", error=str(exc)[:500])


async def collect(client, row, running, pending, prewarmer: ThumbnailPrewarmer | None = None):
    job_id = row["id"]
    remote_id = row["remote_id"]

    if remote_id in running:
        state.missing_since.pop(job_id, None)
        update_job(job_id, "running")
        return

    if remote_id in pending:
        state.missing_since.pop(job_id, None)
        update_job(job_id, "queued")
        return

    response = await client.get(config.COMFY + "/history/" + remote_id)
    response.raise_for_status()
    result = response.json().get(remote_id)

    if not result:
        first_missing = state.missing_since.setdefault(job_id, time.monotonic())

        if time.monotonic() - first_missing > 30:
            update_job(job_id, "uncertain", error="Job missing from ComfyUI queue and history")
            state.missing_since.pop(job_id, None)

        return

    state.missing_since.pop(job_id, None)
    job_status = result.get("status", {})

    if job_status.get("status_str") == "error":
        update_job(job_id, "failed", error="ComfyUI execution failed")
        return

    saved = []
    outputs = result.get("outputs", {})

    for i, image in enumerate(outputs.get("7", {}).get("images", [])):
        response = await client.get(config.COMFY + "/view", params=image)
        response.raise_for_status()

        # A video job's node 7 saves an MP4; everything else saves PNG.
        suffix = ".mp4" if str(image.get("filename", "")).lower().endswith(".mp4") else ".png"
        filename = f"{job_id}_{i}{suffix}"
        target = config.OUTPUT / filename
        temporary = config.OUTPUT / (filename + ".tmp")

        temporary.write_bytes(response.content)
        temporary.replace(target)

        saved.append("/images/" + filename)

    poster = None
    if saved and saved[0].endswith(".mp4"):
        # The first frame stands in for the video wherever a still is needed (thumbnails).
        for still in outputs.get("8", {}).get("images", [])[:1]:
            response = await client.get(config.COMFY + "/view", params=still)
            response.raise_for_status()
            poster = config.OUTPUT / f"{job_id}_poster.png"
            (config.OUTPUT / f"{job_id}_poster.png.tmp").write_bytes(response.content)
            (config.OUTPUT / f"{job_id}_poster.png.tmp").replace(poster)

    if saved:
        update_job(job_id, "completed", saved)
        if prewarmer is not None and row["user_id"]:
            for image in saved:
                prewarmer.enqueue(row["user_id"], poster or config.OUTPUT / image.removeprefix("/images/"))
    elif job_status.get("completed"):
        update_job(job_id, "failed", error="Completed without output images")


async def worker_tick(client, prewarmer: ThumbnailPrewarmer | None = None):
    response = await client.get(config.COMFY + "/queue")
    response.raise_for_status()
    queue = response.json()

    running = {item[1] for item in queue["queue_running"]}
    pending = {item[1] for item in queue["queue_pending"]}

    with connect() as db:
        active = db.execute("""
            SELECT * FROM generations
            WHERE state IN ('queued', 'running')
            AND remote_id IS NOT NULL
            ORDER BY created
        """).fetchall()

    for row in active:
        await collect(client, row, running, pending, prewarmer)

    # Do not submit a second job while ComfyUI is busy.
    if running or pending:
        return

    with connect() as db:
        inflight = db.execute("""
            SELECT COUNT(*) FROM generations
            WHERE state IN ('dispatching','queued','running')
        """).fetchone()[0]

        if inflight:
            return

        next_job = db.execute("""
            SELECT * FROM generations
            WHERE state='waiting'
            ORDER BY created ASC
            LIMIT 1
        """).fetchone()

    if next_job:
        async with gpu_manager.dispatch_slot() as admitted:
            if admitted and not prompt_worker.pending():
                await dispatch(client, next_job)


async def queue_worker(prewarmer: ThumbnailPrewarmer | None = None):
    async with httpx.AsyncClient(timeout=15) as client:
        while True:
            try:
                await worker_tick(client, prewarmer)
            except httpx.HTTPError:
                # GPU offline: preserve pending jobs.
                pass
            except Exception:
                state.log.exception("Queue worker error")

            await asyncio.sleep(1)


def is_busy() -> bool:
    """True if any generation is active or waiting. Used by the AI
    pipeline's GPUResourceManager to defer non-generation GPU tasks
    (Prompt Generator, Image Evaluator, Image Masker) until ComfyUI is
    idle -- a generation always wins the shared GPU."""
    with connect() as db:
        row = db.execute(
            f"SELECT 1 FROM generations WHERE state IN "
            f"({','.join('?' for _ in state.ACTIVE)}) LIMIT 1",
            state.ACTIVE
        ).fetchone()
    return row is not None


async def telemetry_worker(gpu_reader):
    while True:
        try:
            state.gpu_state = await gpu_reader()
        except Exception:
            state.gpu_state = {"online": False}

        await asyncio.sleep(5)


def executing_phase(node: str) -> str:
    """Phase shown for the node ComfyUI is executing (node ids come from workflow()/loaders()).

    Weights are loaded lazily: the text encoder when the prompt is first encoded (node 2), the diffusion
    model when the sampler starts (node 5) and before its first step event. That is why node 5 is "loading"
    until a progress event arrives, and only then "sampling".
    """
    return {
        "1": "loading", "20": "loading", "21": "loading", "22": "loading",
        "2": "encoding", "3": "encoding",
        "5": "loading",
        "8": "upscaling", "81": "sampling",
        "6": "decoding",
        "7": "saving", "None": "saving",
    }.get(node, "processing")


async def progress_worker():
    url = "ws://127.0.0.1:18188/ws?clientId=pony-studio"

    while True:
        try:
            async with websockets.connect(
                url, open_timeout=5, max_size=16 * 1024 * 1024
            ) as socket:

                state.progress_data.clear()
                sampling_start = {}

                async for raw in socket:
                    if not isinstance(raw, str):
                        continue

                    event = json.loads(raw)
                    kind = event.get("type")
                    data = event.get("data") or {}
                    remote_id = data.get("prompt_id")

                    if not remote_id:
                        continue

                    if kind == "progress":
                        value = int(data.get("value", 0))
                        maximum = int(data.get("max", 0))

                        if maximum <= 0:
                            continue

                        now = time.monotonic()
                        previous = state.progress_data.get(remote_id, {})

                        sampling = (
                            str(data.get("node")) in ("5", "81")
                            or previous.get("phase") == "sampling"
                        )

                        rate = None
                        eta = None

                        if sampling:
                            started, first_step = sampling_start.setdefault(
                                remote_id, (now, value)
                            )

                            elapsed = now - started
                            delta = value - first_step

                            if delta > 0 and elapsed > 0:
                                rate = delta / elapsed
                                eta = max(0, (maximum - value) / rate)

                        state.progress_data[remote_id] = {
                            "value": value,
                            "max": maximum,
                            "percent": min(100, round(100 * value / maximum)),
                            "phase": "sampling" if sampling else "processing",
                            "iterations_per_second": (
                                round(rate, 2) if rate is not None else None
                            ),
                            "eta_seconds": (
                                round(eta, 1) if eta is not None else None
                            )
                        }

                    elif kind == "executing":
                        node = str(data.get("node"))

                        phase = executing_phase(node)
                        if node in ("5", "81"):
                            sampling_start.pop(remote_id, None)  # each sampler pass times itself

                        state.progress_data[remote_id] = {
                            "phase": phase,
                            "percent": None
                        }

                    elif kind in ("execution_error", "execution_interrupted", "execution_success"):
                        state.progress_data.pop(remote_id, None)
                        sampling_start.pop(remote_id, None)

                    while len(state.progress_data) > 256:
                        old_id = next(iter(state.progress_data))
                        state.progress_data.pop(old_id)
                        sampling_start.pop(old_id, None)

        except asyncio.CancelledError:
            raise

        except Exception:
            state.progress_data.clear()
            await asyncio.sleep(2)
