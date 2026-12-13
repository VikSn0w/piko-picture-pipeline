from fastapi.testclient import TestClient

import server
from test_evaluate import png_b64


def test_segmentation_requires_and_consumes_gpu_lease(monkeypatch):
    seen = []

    def fake(image, concept):
        seen.append((image.size, concept))
        return {'mask_png': None, 'score': None}

    monkeypatch.setattr(server, 'generate_mask', fake, raising=False)
    with TestClient(server.app) as client:
        lease = client.post('/leases').json()['id']
        route = f'/leases/{lease}/segment'
        body = {'image_b64': png_b64(), 'concept': 'umbrella'}
        result = client.post(route, json=body)
        assert result.status_code == 200 and result.json() == {'mask_png': None, 'score': None}
        assert client.post(route, json=body).status_code == 409
        assert seen == [((64, 48), 'umbrella')]


def test_segmentation_rejects_oversize_before_inference(monkeypatch):
    def never(*_args):
        raise AssertionError('Oversize image reached inference')

    monkeypatch.setattr(server, 'generate_mask', never, raising=False)
    with TestClient(server.app) as client:
        lease = client.post('/leases').json()['id']
        response = client.post(f'/leases/{lease}/segment', json={'image_b64': png_b64((1025, 64)), 'concept': 'cat'})
        assert response.status_code == 422
