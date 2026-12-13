"""Central GPU resource manager for the AI pipeline (Prompt Generator,
Image Evaluator, Image Masker, Image Corrector) sharing the RTX 4090
with ComfyUI.

The Pony Studio dispatcher and AI tasks share an in-process admission lock.
Queued Pony Studio generations take precedence over new AI work, without
preempting a task already in progress. The persisted job state covers active
ComfyUI work after dispatch. External submissions and a remote worker that
continues running after disconnect require separate coordination.

See ROADMAP.md ("GPU Resource Manager") for the design rationale and
ARCHITECTURE.md for how this fits with the rest of backend/services/.
"""

import asyncio
import logging
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Optional

log = logging.getLogger("pony.gpu")

DEFAULT_IDLE_TTL_SECONDS = 300.0


class GPUBusyError(RuntimeError):
    """Could not get exclusive GPU access within the task's timeout
    (ComfyUI was busy, or another AI-pipeline task held the lock)."""


class GPUOutOfMemoryError(RuntimeError):
    """A model load or inference call hit CUDA OOM. Never retried
    automatically -- the caller decides whether to fall back to a
    smaller quantization or surface the failure to the user."""


@dataclass
class ModelHandle:
    key: str
    instance: Any
    unloader: Optional[Callable[[Any], Awaitable[None]]]
    last_used: float = field(default_factory=time.monotonic)


class GPUResourceManager:
    """One process-wide instance (see `gpu_manager` below)."""

    def __init__(self, idle_ttl_seconds: float = DEFAULT_IDLE_TTL_SECONDS):
        self._lock = asyncio.Lock()
        self._models: dict[str, ModelHandle] = {}
        self._idle_ttl = idle_ttl_seconds
        self._reaper_task: Optional[asyncio.Task] = None
        self._reap_interval = 30.0
        # Defaults to "never busy" so tests/standalone use don't need a
        # real ComfyUI queue wired in; main.py overrides this at startup.
        self.comfyui_busy: Callable[[], bool] = lambda: False
        # Last outcome per task owner, for telemetry/debugging.
        self.last_run: dict[str, dict] = {}

    def set_comfyui_busy_check(self, fn: Callable[[], bool]) -> None:
        self.comfyui_busy = fn

    def start(self) -> None:
        if self._reaper_task is None:
            self._reaper_task = asyncio.create_task(self._reap_idle_models())

    async def stop(self) -> None:
        if self._reaper_task:
            self._reaper_task.cancel()
            self._reaper_task = None
        for handle in list(self._models.values()):
            await self._unload(handle)

    async def _reap_idle_models(self) -> None:
        while True:
            await asyncio.sleep(self._reap_interval)
            if self._lock.locked():
                continue  # something may be mid-inference, don't unload under it
            now = time.monotonic()
            stale = [h for h in self._models.values() if now - h.last_used > self._idle_ttl]
            for handle in stale:
                log.info("Unloading idle model %s (idle %.0fs)", handle.key, now - handle.last_used)
                await self._unload(handle)

    async def _unload(self, handle: ModelHandle) -> None:
        self._models.pop(handle.key, None)
        if handle.unloader:
            try:
                await handle.unloader(handle.instance)
            except Exception:
                log.exception("Error unloading model %s", handle.key)

    def vram_headroom_mb(self) -> Optional[int]:
        """Best-effort free VRAM in MB from the same telemetry the GPU
        card in the UI uses. None means "unknown" (GPU node unreachable)
        -- callers must treat that as "proceed with caution", not as
        "plenty of room"."""
        from backend import state
        gpu = state.gpu_state
        if not gpu or not gpu.get("online"):
            return None
        total, used = gpu.get("memory_total"), gpu.get("memory_used")
        if total is None or used is None:
            return None
        return int(total) - int(used)

    @asynccontextmanager
    async def dispatch_slot(self):
        """Let the queue poll and collect while AI holds the admission lock."""
        if self._lock.locked():
            yield False
            return
        async with self._lock:
            yield True

    @asynccontextmanager
    async def acquire(self, owner: str, timeout: float = 30.0):
        """Reserve the GPU for AI, yielding to queued Pony Studio jobs."""
        deadline = time.monotonic() + timeout
        try:
            async with asyncio.timeout(timeout):
                while True:
                    if not self.comfyui_busy():
                        await self._lock.acquire()
                        admitted = False
                        try:
                            # Work may have arrived while we waited for the lock.
                            admitted = not self.comfyui_busy() and time.monotonic() < deadline
                            if admitted:
                                break
                        finally:
                            if not admitted:
                                self._lock.release()
                    await asyncio.sleep(min(0.5, max(0, deadline - time.monotonic())))
        except TimeoutError as exc:
            raise GPUBusyError(f"{owner}: GPU unavailable within {timeout}s") from exc

        try:
            yield
        finally:
            self._lock.release()

    async def get_model(self, key: str, loader: Callable[[], Awaitable[Any]],
                         unloader: Optional[Callable[[Any], Awaitable[None]]] = None) -> Any:
        """Cached model instance, loaded on demand. Call only while
        holding `acquire()` -- it does not lock on its own, so a caller
        can load once and run several inferences under one lock."""
        handle = self._models.get(key)
        if handle is None:
            log.info("Loading model %s", key)
            instance = await loader()
            handle = ModelHandle(key=key, instance=instance, unloader=unloader)
            self._models[key] = handle
        handle.last_used = time.monotonic()
        return handle.instance

    async def run_task(self, *, owner: str, model_key: str,
                        loader: Callable[[], Awaitable[Any]],
                        infer: Callable[[Any], Awaitable[Any]],
                        unloader: Optional[Callable[[Any], Awaitable[None]]] = None,
                        timeout: float = 60.0) -> Any:
        """Run one AI-pipeline inference end to end: wait/acquire the
        GPU, load the model if needed, run inference under an overall
        timeout, translate CUDA OOM into GPUOutOfMemoryError (never
        silently retried), record the outcome for telemetry."""
        started = time.monotonic()
        try:
            async with self.acquire(owner, timeout=timeout):
                model = await self.get_model(model_key, loader, unloader)
                try:
                    result = await asyncio.wait_for(infer(model), timeout=timeout)
                except asyncio.TimeoutError:
                    self.last_run[owner] = {"ok": False, "error": "timeout", "at": time.time()}
                    raise
                except Exception as exc:
                    if _looks_like_cuda_oom(exc):
                        self.last_run[owner] = {"ok": False, "error": "oom", "at": time.time()}
                        raise GPUOutOfMemoryError(str(exc)) from exc
                    self.last_run[owner] = {"ok": False, "error": str(exc), "at": time.time()}
                    raise
        except GPUBusyError:
            self.last_run[owner] = {"ok": False, "error": "gpu_busy", "at": time.time()}
            raise

        self.last_run[owner] = {"ok": True, "duration": time.monotonic() - started, "at": time.time()}
        return result


def _looks_like_cuda_oom(exc: Exception) -> bool:
    msg = str(exc).lower()
    return "out of memory" in msg or "cuda oom" in msg or "cudnn_status_alloc_failed" in msg


gpu_manager = GPUResourceManager()
