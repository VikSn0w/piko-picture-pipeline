"""Bounded, process-local WebP thumbnail cache; never an authorization source."""

import asyncio
import io
import logging
from functools import lru_cache
from pathlib import Path
from threading import Lock

from PIL import Image, ImageOps

MAX_SIDE = 480
MAX_SOURCE_PIXELS = 32 * 1024 * 1024
MAX_ENCODED_BYTES = 256 * 1024
CACHE_ENTRIES = 128
_decode_lock = Lock()


class UnsupportedSource(ValueError):
    pass


@lru_cache(maxsize=CACHE_ENTRIES)
def _render(owner_id: str, path: Path, fingerprint: tuple[int, ...]) -> bytes:
    # One full-size decode at a time; hits do not acquire this lock.
    with _decode_lock, Image.open(path) as source:
        if source.width * source.height > MAX_SOURCE_PIXELS or source.format not in {'PNG', 'JPEG', 'WEBP'}:
            raise UnsupportedSource
        image = ImageOps.exif_transpose(source)
        image.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
        image = image.convert('RGBA' if 'A' in image.getbands() or 'transparency' in image.info else 'RGB')
        buf = io.BytesIO()
        image.save(buf, 'WEBP', quality=78, method=3)
        data = buf.getvalue()
        if len(data) > MAX_ENCODED_BYTES:
            raise UnsupportedSource
        return data


def thumbnail(owner_id: str, path: Path) -> bytes:
    stat = path.stat()
    return _render(owner_id, path, (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns))


class ThumbnailPrewarmer:
    """Best-effort FIFO for new output only; the collector never waits for it."""

    def __init__(self, capacity: int = 16):
        if capacity < 1:
            raise ValueError('capacity must be positive')
        self._queue: asyncio.Queue[tuple[str, Path]] = asyncio.Queue(maxsize=capacity)

    def enqueue(self, owner_id: str, path: Path) -> bool:
        try:
            self._queue.put_nowait((owner_id, path))
        except asyncio.QueueFull:
            return False  # the normal on-demand path still works
        return True

    async def join(self) -> None:
        await self._queue.join()

    async def run(self) -> None:
        while True:
            owner_id, path = await self._queue.get()
            try:
                await asyncio.to_thread(thumbnail, owner_id, path)
            except (OSError, UnsupportedSource, Image.DecompressionBombError):
                pass  # source may have been deleted, unsupported, or replaced
            except Exception as exc:
                logging.getLogger(__name__).warning('Thumbnail prewarm failed: %s', type(exc).__name__)
            finally:
                self._queue.task_done()
