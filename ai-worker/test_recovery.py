"""Exercise the worker over TCP with deterministic inference and real SQLite."""

import asyncio
import socket
import time
from threading import Event, Thread
from uuid import uuid4

import httpx
import pytest
import uvicorn

import server
from backend import config
from backend.database import init_schema
from backend.models import Generation
from backend.services import comfyui, prompt_worker
from backend.services.gallery import enqueue
from backend.services.gpu_manager import GPUResourceManager


def test_cancelled_http_request_recovers_only_after_gpu_work_stops(tmp_path, monkeypatch):
    started, finish = Event(), Event()

    def generate(_):
        started.set()
        assert finish.wait(10)
        return '{}'

    monkeypatch.setattr(server, 'generate', generate)
    monkeypatch.setattr(config, 'DB', tmp_path / 'studio.sqlite3')
    init_schema()
    manager = GPUResourceManager()
    manager.set_comfyui_busy_check(comfyui.is_busy)
    monkeypatch.setattr(comfyui, 'gpu_manager', manager)
    submissions = []

    def renderer(req):
        if req.method == 'GET':
            return httpx.Response(200, json={'queue_running': [], 'queue_pending': []})
        if req.url.path == '/free':  # VRAM unload before a leased call is not a render submission
            return httpx.Response(200)
        submissions.append(req)
        return httpx.Response(200, json={'prompt_id': str(uuid4())})

    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
        preview = uvicorn.Server(uvicorn.Config(server.app, log_level='error', access_log=False))
        thread = Thread(target=preview.run, kwargs={'sockets': [sock]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 5
            while not preview.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.01)
            assert preview.started

            async def scenario():
                async with (
                    httpx.AsyncClient(base_url=f'http://127.0.0.1:{port}', trust_env=False) as worker,
                    httpx.AsyncClient(transport=httpx.MockTransport(renderer)) as renderer_client,
                ):
                    operation = asyncio.create_task(prompt_worker.propose(worker, renderer_client, {'description': 'Castle'}, manager=manager))
                    assert await asyncio.to_thread(started.wait, 5)
                    assert not await prompt_worker.recover_tick(worker, manager=manager)
                    operation.cancel()
                    with pytest.raises(asyncio.CancelledError):
                        await operation
                    # A fresh dispatcher has no in-memory knowledge of the cancelled request.
                    resumed_manager = GPUResourceManager()
                    resumed_manager.set_comfyui_busy_check(comfyui.is_busy)
                    monkeypatch.setattr(comfyui, 'gpu_manager', resumed_manager)
                    enqueue([Generation(prompt='Castle')], 'test-user')
                    assert not await prompt_worker.recover_tick(worker, manager=resumed_manager)
                    await comfyui.worker_tick(renderer_client)
                    assert not submissions
                    recovery = asyncio.create_task(
                        prompt_worker.recovery_worker(str(worker.base_url), manager=resumed_manager)
                    )
                    try:
                        finish.set()
                        async with asyncio.timeout(5):
                            while prompt_worker.pending():
                                await asyncio.sleep(0.02)
                        await comfyui.worker_tick(renderer_client)
                        assert len(submissions) == 1
                    finally:
                        recovery.cancel()
                        with pytest.raises(asyncio.CancelledError):
                            await recovery

            asyncio.run(scenario())
        finally:
            finish.set()
            preview.should_exit = True
            thread.join(timeout=5)
            assert not thread.is_alive()
