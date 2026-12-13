"""LoRA files known to ComfyUI: listing and validation of the names a job asks for."""

import httpx
from fastapi import HTTPException

from backend import config


async def available() -> list[str]:
    try:
        async with httpx.AsyncClient(timeout=5, trust_env=False) as client:
            response = await client.get(config.COMFY + "/object_info/LoraLoader")
            response.raise_for_status()
            return list(response.json()["LoraLoader"]["input"]["required"]["lora_name"][0])
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
        raise HTTPException(503, "GPU backend unavailable") from None


async def validate(items) -> None:
    """422 for a LoRA ComfyUI does not have; does nothing (and no ComfyUI call) when no job uses one."""
    wanted = {lora.name for item in items for lora in item.loras}
    if not wanted:
        return
    unknown = sorted(wanted - set(await available()))
    if unknown:
        raise HTTPException(422, f"Unknown LoRA: {', '.join(unknown)}")
