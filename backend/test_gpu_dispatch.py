import asyncio
from uuid import uuid4

import httpx
import pytest

from backend import config
from backend.database import connect, init_schema
from backend.models import Generation
from backend.services import comfyui
from backend.services.gallery import enqueue
from backend.services.gpu_manager import GPUBusyError, GPUResourceManager


@pytest.fixture
def manager(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'DB', tmp_path / 'studio.sqlite3')
    init_schema()
    manager = GPUResourceManager()
    manager.set_comfyui_busy_check(comfyui.is_busy)
    monkeypatch.setattr(comfyui, 'gpu_manager', manager, raising=False)
    return manager


def test_job_waits_while_ai_holds_gpu_then_dispatches(manager):
    requests = []

    def handle(request):
        requests.append(request.method)
        if request.method == 'GET':
            return httpx.Response(200, json={'queue_running': [], 'queue_pending': []})
        return httpx.Response(200, json={'prompt_id': str(uuid4())})

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            async with manager.acquire('proposal'):
                enqueue([Generation(prompt='Castle')], 'test-user')
                await comfyui.worker_tick(client)
                assert 'POST' not in requests
            await comfyui.worker_tick(client)
        assert requests.count('POST') == 1
        with connect() as db:
            row = db.execute('SELECT state, remote_id FROM generations').fetchone()
        assert row['state'] == 'queued' and row['remote_id']

    asyncio.run(scenario())


def test_remote_timeout_blocks_dispatch_until_worker_confirms_release(manager):
    from backend.services import prompt_worker

    lease_id = str(uuid4())
    posts = []
    stopped = False

    def remote(req):
        if req.method == 'DELETE':
            return httpx.Response(204 if stopped else 409)
        if req.url.path == '/leases':
            return httpx.Response(201, json={'id': lease_id})
        raise httpx.ReadTimeout('Connection lost', request=req)

    def renderer(req):
        if req.method == 'GET':
            return httpx.Response(200, json={'queue_running': [], 'queue_pending': []})
        if req.url.path == '/free':  # VRAM unload before a leased call is not a render submission
            return httpx.Response(200)
        posts.append(req)
        return httpx.Response(200, json={'prompt_id': str(uuid4())})

    async def scenario():
        nonlocal stopped
        async with httpx.AsyncClient(base_url='http://127.0.0.1:8189', transport=httpx.MockTransport(remote)) as worker, httpx.AsyncClient(transport=httpx.MockTransport(renderer)) as renderer_client:
            with pytest.raises(httpx.ReadTimeout):
                await prompt_worker.propose(worker, renderer_client, {'description': 'Castle'}, manager=manager)
            enqueue([Generation(prompt='Castle')], 'test-user')
            await comfyui.worker_tick(renderer_client)
            assert not posts
            assert not await prompt_worker.reconcile(worker)
            stopped = True
            assert await prompt_worker.reconcile(worker)
            await comfyui.worker_tick(renderer_client)
            assert len(posts) == 1

    asyncio.run(scenario())


def test_waiting_ai_checks_queue_again_after_getting_lock(manager):
    checked = asyncio.Event()

    def busy():
        checked.set()
        return comfyui.is_busy()

    async def try_ai():
        with pytest.raises(GPUBusyError):
            async with manager.acquire('proposal', timeout=0.15):
                pytest.fail('A queued generation must take precedence')

    async def scenario():
        async with manager.acquire('first'):
            manager.set_comfyui_busy_check(busy)
            attempt = asyncio.create_task(try_ai())
            await checked.wait()
            enqueue([Generation(prompt='Castle')], 'test-user')
        await attempt

    asyncio.run(scenario())


def test_leased_call_unloads_comfyui_models_before_taking_the_worker(manager):
    from backend.services import prompt_worker

    seen = []

    def remote(req):
        seen.append(('worker', req.url.path))
        if req.url.path == '/leases':
            return httpx.Response(200, json={'id': str(uuid4())})
        return httpx.Response(200, json={'ok': True})

    def renderer(req):
        seen.append(('comfy', req.url.path))
        return httpx.Response(200, json={'queue_running': [], 'queue_pending': []})

    async def scenario():
        async with httpx.AsyncClient(base_url='http://127.0.0.1:8189', transport=httpx.MockTransport(remote)) as worker, httpx.AsyncClient(transport=httpx.MockTransport(renderer)) as renderer_client:
            await prompt_worker.propose(worker, renderer_client, {'description': 'Castle'}, manager=manager)

    asyncio.run(scenario())
    assert seen.index(('comfy', '/free')) < seen.index(('worker', '/leases'))
