"""Bound the input and convert the worker mask to Revise's native-size PNG."""

import base64
import binascii
import io
from pathlib import Path

from PIL import Image

MAX_MASK_BASE64 = 2_000_000


def prepare(path: Path) -> tuple[str, tuple[int, int], tuple[int, int]]:
    with Image.open(path) as source:
        native_size = source.size
        if max(native_size) > 2048:
            raise ValueError('Image Masker supports sources up to 2048 pixels per side')
        image = source.convert('RGB')
    image.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    image.save(buffer, 'JPEG', quality=92)
    return base64.b64encode(buffer.getvalue()).decode('ascii'), image.size, native_size


def native_mask(encoded: str, expected: tuple[int, int], native_size: tuple[int, int]) -> str:
    try:
        raw = base64.b64decode(encoded, validate=True)
        with Image.open(io.BytesIO(raw)) as source:
            if source.format != 'PNG' or source.mode != 'L' or source.size != expected:
                raise ValueError('Invalid mask dimensions or format')
            mask = source.point(lambda value: 255 if value >= 128 else 0)
        if mask.getbbox() is None:
            raise ValueError('Empty mask')
    except (binascii.Error, OSError, Image.DecompressionBombError) as exc:
        raise ValueError('Invalid worker mask') from exc
    mask = mask.resize(native_size, Image.Resampling.NEAREST)
    buffer = io.BytesIO()
    mask.save(buffer, 'PNG')
    return base64.b64encode(buffer.getvalue()).decode('ascii')
