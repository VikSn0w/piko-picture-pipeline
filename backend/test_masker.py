import base64
import io
from uuid import uuid4

import pytest
from PIL import Image

from backend.conftest import enable_auth
from backend.test_evaluator import completed_job, csrf

URL = '/api/assisted/masks'


def encoded_mask(size=(1024, 768)):
    mask = Image.new('L', size)
    mask.paste(255, (120, 160, 300, 400))
    out = io.BytesIO()
    mask.save(out, 'PNG')
    return base64.b64encode(out.getvalue()).decode()


def test_text_mask_returns_native_size_without_enqueuing(client, monkeypatch):
    from backend.services import prompt_worker

    enable_auth(client)
    job, image = completed_job('admin')
    body = {'job_id': job, 'image': image, 'concept': ' transparent umbrella '}
    assert client.post(URL, json=body, headers=csrf(client)).status_code == 404
    monkeypatch.setenv('PONY_ENABLE_IMAGE_MASKER', '1')
    calls = []

    async def segment(worker, renderer, payload):
        calls.append(payload)
        assert payload['concept'] == 'transparent umbrella'
        with Image.open(io.BytesIO(base64.b64decode(payload['image_b64']))) as source:
            assert source.size == (1024, 768)
        return {'mask_png': encoded_mask(), 'score': 0.8}

    monkeypatch.setattr(prompt_worker, 'segment', segment)
    assert client.post(URL, json=body).status_code == 403
    assert client.post(URL, json={**body, 'job_id': str(uuid4())}, headers=csrf(client)).status_code == 404
    assert not calls
    response = client.post(URL, json=body, headers=csrf(client))
    assert response.status_code == 200, response.text
    result = response.json()
    assert result['score'] == 0.8 and result['model'] == 'SAM 3'
    with Image.open(io.BytesIO(base64.b64decode(result['mask_png']))) as mask:
        assert mask.mode == 'L' and mask.size == (2048, 1536)
        assert mask.getpixel((240, 320)) == 255 and mask.getpixel((0, 0)) == 0
    assert [item['id'] for item in client.get('/api/generations').json()] == [job]


@pytest.mark.parametrize('reply, status', [
    ({'mask_png': None, 'score': None}, 200),
    ({'mask_png': 'not-valid-base64!', 'score': 0.9}, 502),
    ({'mask_png': encoded_mask((64, 64)), 'score': 0.9}, 502),
])
def test_mask_no_match_and_invalid_worker_outputs(client, monkeypatch, reply, status):
    from backend.services import prompt_worker

    enable_auth(client)
    job, image = completed_job('admin')
    monkeypatch.setenv('PONY_ENABLE_IMAGE_MASKER', '1')

    async def segment(*_args):
        return reply

    monkeypatch.setattr(prompt_worker, 'segment', segment)
    response = client.post(URL, json={'job_id': job, 'image': image, 'concept': 'cat'}, headers=csrf(client))
    assert response.status_code == status, response.text
    if status == 200:
        assert response.json()['mask_png'] is None
