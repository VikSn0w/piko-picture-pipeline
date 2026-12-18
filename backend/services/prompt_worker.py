"""Private prompt worker transport and lease recovery."""

import asyncio
import logging
import os
import time
from uuid import UUID

import httpx

from backend import config
from backend.database import connect
from backend.services.gpu_manager import GPUBusyError, GPUResourceManager, gpu_manager


WORKER_URL = "http://127.0.0.1:18189/"

# The call in flight, for the progress line in the UI. One GPU, one lease: there is at most one.
# It carries no content, only what the GPU is doing.
activity: dict[str, object] | None = None


def _begin_activity(operation: str) -> dict[str, object] | None:
    """Claim the progress slot; None if another call already holds it (it then keeps reporting)."""
    global activity
    if activity is not None:
        return None
    activity = {'operation': operation, 'phase': 'waiting', 'since': time.monotonic()}
    return activity


def _end_activity(mine: dict[str, object] | None) -> None:
    global activity
    if mine is not None and activity is mine:
        activity = None


async def status(worker: httpx.AsyncClient) -> dict[str, object]:
    """idle | waiting | freeing | loading | running | working (working: the worker did not say)."""
    current = activity
    if current is None:
        return {'phase': 'idle', 'operation': None, 'elapsed_seconds': None}
    phase = str(current['phase'])
    if phase == 'working':
        try:
            reply = await worker.get('health', timeout=1.5)
            stage = reply.json().get('stage')
            phase = stage if stage in ('loading', 'running') else 'working'
        except (httpx.HTTPError, ValueError, AttributeError):
            pass
    return {'phase': phase, 'operation': current['operation'],
            'elapsed_seconds': round(time.monotonic() - float(current['since']), 1)}


def enabled() -> bool:
    return os.environ.get("PONY_ENABLE_PROMPT_WORKER") == "1"


def evaluator_enabled() -> bool:
    return os.environ.get("PONY_ENABLE_IMAGE_EVALUATOR") == "1"


def masker_enabled() -> bool:
    return os.environ.get("PONY_ENABLE_IMAGE_MASKER") == "1"


async def segment(worker: httpx.AsyncClient, renderer: httpx.AsyncClient, payload: dict[str, str],
                  *, manager: GPUResourceManager = gpu_manager) -> dict[str, object]:
    return await _leased_call(worker, renderer, 'segment', payload, manager=manager)


def pending() -> bool:
    with connect() as db:
        return db.execute('SELECT 1 FROM prompt_worker_lease WHERE slot=1').fetchone() is not None


async def reconcile(worker: httpx.AsyncClient) -> bool:
    """Clear the durable gate only after the same worker acknowledges release."""
    with connect() as db:
        lease = db.execute('SELECT lease_id, worker_url FROM prompt_worker_lease WHERE slot=1').fetchone()
    if lease is None:
        return True
    if str(worker.base_url) != lease['worker_url']:
        return False
    try:
        reply = await worker.delete(f"leases/{lease['lease_id']}", timeout=3)
    except httpx.RequestError:
        return False
    if reply.status_code != 204:
        return False
    with connect() as db:
        db.execute('DELETE FROM prompt_worker_lease WHERE slot=1 AND lease_id=? AND worker_url=?', tuple(lease))
    return True


async def recover_tick(
    worker: httpx.AsyncClient, *, manager: GPUResourceManager = gpu_manager,
) -> bool:
    # Do not revoke a newly reserved lease before its submit reaches the GPU node.
    async with manager.dispatch_slot() as admitted:
        return admitted and await reconcile(worker)


async def recovery_worker(base_url: str, *, manager: GPUResourceManager = gpu_manager) -> None:
    log = logging.getLogger(__name__)
    async with httpx.AsyncClient(base_url=base_url, trust_env=False) as worker:
        while True:
            try:
                if pending():
                    await recover_tick(worker, manager=manager)
            except Exception:
                log.exception('Could not reconcile the prompt worker lease')
            await asyncio.sleep(2)


async def propose(
    worker: httpx.AsyncClient,
    renderer: httpx.AsyncClient,
    payload: dict[str, str],
    *,
    manager: GPUResourceManager = gpu_manager,
) -> dict[str, object]:
    return await _leased_call(worker, renderer, 'propose', payload, manager=manager)


async def persona_draft(
    worker: httpx.AsyncClient,
    renderer: httpx.AsyncClient,
    payload: dict[str, str],
    *,
    manager: GPUResourceManager = gpu_manager,
) -> dict[str, object]:
    return await _leased_call(worker, renderer, 'persona', payload, manager=manager)


async def evaluate(
    worker: httpx.AsyncClient,
    renderer: httpx.AsyncClient,
    payload: dict[str, str],
    *,
    manager: GPUResourceManager = gpu_manager,
) -> dict[str, object]:
    return await _leased_call(worker, renderer, 'evaluate', payload, manager=manager)


async def refine(
    worker: httpx.AsyncClient,
    renderer: httpx.AsyncClient,
    payload: dict[str, object],
    *,
    manager: GPUResourceManager = gpu_manager,
) -> dict[str, object]:
    return await _leased_call(worker, renderer, 'refine', payload, manager=manager)


async def _free_comfyui_vram(renderer: httpx.AsyncClient) -> None:
    """Unload ComfyUI's resident models before the worker loads its own (queue already checked idle).

    Z-Image-Turbo alone keeps ~13 GB resident on the 24 GB card, which leaves the worker's model without room
    (503 "Not enough GPU memory"). The next render reloads what it needs. Best effort: a failure here only
    means the worker may report its own out-of-memory error.
    """
    try:
        reply = await renderer.post(config.COMFY + '/free', json={'unload_models': True, 'free_memory': True}, timeout=5)
        reply.raise_for_status()
        await asyncio.sleep(1.5)  # ComfyUI applies the flags on its next loop iteration
    except httpx.HTTPError:
        pass


async def _leased_call(
    worker: httpx.AsyncClient,
    renderer: httpx.AsyncClient,
    operation: str,
    payload: dict[str, object],
    *,
    manager: GPUResourceManager,
) -> dict[str, object]:
    """One inference on the shared GPU worker, behind the durable lease gate."""
    mine = _begin_activity(operation)
    try:
        return await _leased_call_inner(worker, renderer, operation, payload, manager, mine)
    finally:
        _end_activity(mine)


async def _leased_call_inner(worker, renderer, operation, payload, manager, mine):
    async with manager.acquire('ai-worker'):
        if pending():
            raise GPUBusyError('Previous prompt lease has not been released')
        reply = await renderer.get(config.COMFY + '/queue', timeout=3)
        reply.raise_for_status()
        queue = reply.json()
        if queue['queue_running'] or queue['queue_pending'] or manager.comfyui_busy():
            raise GPUBusyError('ComfyUI has queued work')
        if mine is not None:
            mine['phase'] = 'freeing'
        await _free_comfyui_vram(renderer)
        reservation = await worker.post('leases', timeout=3)
        reservation.raise_for_status()
        lease_id = str(UUID(reservation.json()['id']))
        with connect() as db:
            db.execute('INSERT INTO prompt_worker_lease VALUES (1, ?, ?)', (lease_id, str(worker.base_url)))
        try:
            if manager.comfyui_busy():
                raise GPUBusyError('ComfyUI has queued work')
            if mine is not None:
                mine['phase'] = 'working'
            reply = await worker.post(f'leases/{lease_id}/{operation}', json=payload, timeout=140)
            reply.raise_for_status()
            result = reply.json()
            if not isinstance(result, dict):
                raise ValueError('AI worker returned a non-object response')
            return result
        finally:
            # Cancellation, timeout or transport failure is not proof of GPU completion.
            # If this cannot finish, the dispatcher still sees the persisted gate.
            await reconcile(worker)
