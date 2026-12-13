import io
from pathlib import Path

from PIL import Image

from backend import config
from backend.conftest import ADMIN_PW, enable_auth
from backend.test_evaluator import completed_job, csrf


def test_thumbnail_owner_only_even_after_cache_is_warm(client):
    enable_auth(client)
    job, image = completed_job('admin', size=(960, 640))
    url = f'/api/generations/{job}/thumbnail'
    params = {'image': image}
    result = client.post('/api/admin/users', json={'username': 'alice'}, headers=csrf(client))
    password = result.json()['temporary_password']
    result = client.get(url, params=params)
    assert result.status_code == 200
    assert result.headers['content-type'] == 'image/webp'
    assert result.headers['cache-control'] == 'private, no-store'
    with Image.open(io.BytesIO(result.content)) as thumb:
        assert thumb.size == (480, 320)
    original = client.get(image)
    assert original.headers['content-type'] == 'image/png'
    with Image.open(io.BytesIO(original.content)) as full:
        assert full.size == (960, 640)
    client.cookies.clear()
    assert client.get(url, params=params).status_code == 401
    token = client.post('/api/auth/tokens', json={'username': 'admin', 'password': ADMIN_PW}).json()['token']
    assert client.get(url, params=params, headers={'Authorization': f'Bearer {token}'}).content == result.content
    assert client.post('/api/auth/login', json={'username': 'alice', 'password': password}).status_code == 200
    assert client.get(url, params=params).status_code == 404
    client.cookies.clear()
    client.post('/api/auth/login', json={'username': 'admin', 'password': ADMIN_PW})
    other, other_image = completed_job('alice', size=(960, 640))
    assert client.get(f'/api/generations/{other}/thumbnail', params={'image': other_image}).status_code == 404


def test_thumbnail_deleted_source_is_not_served_from_cache(client):
    enable_auth(client)
    job, image = completed_job('admin', size=(320, 240))
    url = f'/api/generations/{job}/thumbnail'
    params = {'image': image}
    source = config.OUTPUT / Path(image).name
    saved = source.read_bytes()
    response = client.get(url, params=params)
    assert response.status_code == 200
    with Image.open(io.BytesIO(response.content)) as thumb:
        assert thumb.size == (320, 240)
    assert client.post(f'/api/generations/{job}/gallery', json={**params, 'delete': True}, headers=csrf(client)).status_code == 200
    assert client.get(url, params=params).status_code == 404
    source.write_bytes(saved)
    assert client.get(url, params=params).status_code == 404


def test_completed_output_can_be_prewarmed_without_blocking_or_growing_queue(tmp_path):
    import asyncio

    from backend.services.thumbnails import _render, ThumbnailPrewarmer, thumbnail

    first = tmp_path / 'first.png'
    Image.new('RGB', (960, 640)).save(first)

    async def run():
        prewarmer = ThumbnailPrewarmer(capacity=1)
        before = _render.cache_info()
        assert prewarmer.enqueue('owner', first)
        assert not prewarmer.enqueue('owner', tmp_path / 'overflow.png')
        assert _render.cache_info() == before  # enqueue performs no decoding
        task = asyncio.create_task(prewarmer.run())
        try:
            await asyncio.wait_for(prewarmer.join(), timeout=5)
            assert _render.cache_info().misses == before.misses + 1
            assert thumbnail('owner', first)
            assert _render.cache_info().hits == before.hits + 1
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    asyncio.run(run())


def test_collector_marks_output_completed_then_schedules_thumbnail(client):
    import asyncio
    from uuid import uuid4

    import httpx

    from backend.database import connect
    from backend.services.comfyui import collect
    from backend.services.thumbnails import ThumbnailPrewarmer, _render

    enable_auth(client)
    job, _ = completed_job('admin', size=(960, 640))
    remote_id = str(uuid4())
    output = io.BytesIO()
    Image.new('RGB', (960, 640), 'blue').save(output, 'PNG')
    with connect() as db:
        db.execute("UPDATE generations SET state='running', remote_id=? WHERE id=?", (remote_id, job))
        row = db.execute('SELECT * FROM generations WHERE id=?', (job,)).fetchone()

    def renderer(request):
        if request.url.path == f'/history/{remote_id}':
            return httpx.Response(200, json={remote_id: {'outputs': {'7': {'images': [{'filename': 'fixture.png'}]}}}})
        assert request.url.path == '/view'
        return httpx.Response(200, content=output.getvalue())

    async def finish():
        prewarmer = ThumbnailPrewarmer()
        before = _render.cache_info()
        async with httpx.AsyncClient(transport=httpx.MockTransport(renderer)) as renderer_client:
            await collect(renderer_client, row, set(), set(), prewarmer)
        with connect() as db:
            assert db.execute('SELECT state FROM generations WHERE id=?', (job,)).fetchone()[0] == 'completed'
        assert _render.cache_info() == before
        task = asyncio.create_task(prewarmer.run())
        try:
            await asyncio.wait_for(prewarmer.join(), timeout=5)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    asyncio.run(finish())
    before = _render.cache_info()
    assert client.get(f'/api/generations/{job}/thumbnail', params={'image': f'/images/{job}_0.png'}).status_code == 200
    assert _render.cache_info().hits == before.hits + 1


def test_thumbnails_unavailable_without_account_auth(client):
    job, image = completed_job('admin', size=(320, 240))
    assert client.get(f'/api/generations/{job}/thumbnail', params={'image': image}).status_code == 404
