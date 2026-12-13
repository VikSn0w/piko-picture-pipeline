"""Tests for the GPU resource manager (backend/services/gpu_manager.py).

No real model/GPU involved: loader/infer are fake async callables so the
manager's locking, priority, timeout, OOM-translation and idle-unload
logic is verified in isolation, independent of ComfyUI or any AI model
being installed yet.
"""

import asyncio
import time

from backend.services.gpu_manager import GPUBusyError, GPUOutOfMemoryError, GPUResourceManager


def run(coro):
    return asyncio.run(coro)


def test_run_task_loads_once_and_caches_model():
    mgr = GPUResourceManager()
    load_count = 0

    async def loader():
        nonlocal load_count
        load_count += 1
        return {"model": "fake"}

    async def infer(model):
        return model["model"]

    async def go():
        r1 = await mgr.run_task(owner="eval", model_key="fake-model", loader=loader, infer=infer)
        r2 = await mgr.run_task(owner="eval", model_key="fake-model", loader=loader, infer=infer)
        return r1, r2

    r1, r2 = run(go())
    assert r1 == r2 == "fake"
    assert load_count == 1  # second run_task reused the cached model
    assert mgr.last_run["eval"]["ok"] is True


def test_waits_for_comfyui_then_runs():
    mgr = GPUResourceManager()
    comfyui_busy_until = time.monotonic() + 0.3
    mgr.set_comfyui_busy_check(lambda: time.monotonic() < comfyui_busy_until)

    async def loader():
        return "m"

    async def infer(model):
        return "done"

    async def go():
        started = time.monotonic()
        result = await mgr.run_task(owner="prompt_gen", model_key="k", loader=loader, infer=infer, timeout=5)
        return result, time.monotonic() - started

    result, elapsed = run(go())
    assert result == "done"
    assert elapsed >= 0.3  # really waited for ComfyUI to free up, not a race


def test_gpu_busy_timeout_raises_without_running_inference():
    mgr = GPUResourceManager()
    mgr.set_comfyui_busy_check(lambda: True)  # ComfyUI never frees up
    infer_called = False

    async def loader():
        return "m"

    async def infer(model):
        nonlocal infer_called
        infer_called = True
        return "done"

    async def go():
        await mgr.run_task(owner="masker", model_key="k", loader=loader, infer=infer, timeout=0.2)

    try:
        run(go())
        assert False, "expected GPUBusyError"
    except GPUBusyError:
        pass
    assert infer_called is False
    assert mgr.last_run["masker"]["error"] == "gpu_busy"


def test_inference_timeout_is_surfaced():
    mgr = GPUResourceManager()

    async def loader():
        return "m"

    async def infer(model):
        await asyncio.sleep(10)

    async def go():
        await mgr.run_task(owner="corrector", model_key="k", loader=loader, infer=infer, timeout=0.2)

    try:
        run(go())
        assert False, "expected TimeoutError"
    except asyncio.TimeoutError:
        pass
    assert mgr.last_run["corrector"]["error"] == "timeout"


def test_cuda_oom_is_translated_and_not_retried():
    mgr = GPUResourceManager()
    attempts = 0

    async def loader():
        return "m"

    async def infer(model):
        nonlocal attempts
        attempts += 1
        raise RuntimeError("CUDA out of memory. Tried to allocate 2.00 GiB")

    async def go():
        await mgr.run_task(owner="evaluator", model_key="k", loader=loader, infer=infer)

    try:
        run(go())
        assert False, "expected GPUOutOfMemoryError"
    except GPUOutOfMemoryError:
        pass
    assert attempts == 1  # never silently retried
    assert mgr.last_run["evaluator"]["error"] == "oom"


def test_two_tasks_never_run_concurrently():
    mgr = GPUResourceManager()
    overlap = []
    running = {"n": 0}

    async def loader():
        return "m"

    async def infer(model):
        running["n"] += 1
        overlap.append(running["n"])
        await asyncio.sleep(0.1)
        running["n"] -= 1
        return "ok"

    async def go():
        await asyncio.gather(
            mgr.run_task(owner="a", model_key="k", loader=loader, infer=infer, timeout=5),
            mgr.run_task(owner="b", model_key="k", loader=loader, infer=infer, timeout=5),
        )

    run(go())
    assert max(overlap) == 1  # never two concurrent inferences


def test_idle_model_is_unloaded_by_reaper():
    mgr = GPUResourceManager(idle_ttl_seconds=0.1)
    mgr._reap_interval = 0.05
    unloaded = []

    async def loader():
        return "m"

    async def unloader(instance):
        unloaded.append(instance)

    async def infer(model):
        return "ok"

    async def go():
        await mgr.run_task(owner="a", model_key="k", loader=loader, infer=infer, unloader=unloader)
        mgr.start()
        await asyncio.sleep(0.4)
        await mgr.stop()

    run(go())
    assert unloaded == ["m"]
    assert "k" not in mgr._models


def test_vram_headroom_unknown_when_gpu_offline():
    from backend import state
    mgr = GPUResourceManager()
    state.gpu_state = {"online": False}
    assert mgr.vram_headroom_mb() is None
    state.gpu_state = {"online": True, "memory_total": 24564, "memory_used": 7346}
    assert mgr.vram_headroom_mb() == 24564 - 7346
