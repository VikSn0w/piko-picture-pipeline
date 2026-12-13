"""Start from a reference: private uploads that seed img2img jobs."""

import base64
import io

import pytest
from PIL import Image

from backend.conftest import enable_auth
from backend.test_evaluator import csrf
from backend.test_revisions import make_user


def encoded(size=(640, 480), fmt="PNG", exif_orientation=None):
    image = Image.new("RGB", size, (200, 40, 40))
    buffer = io.BytesIO()
    kwargs = {}
    if exif_orientation:
        exif = Image.Exif()
        exif[0x0112] = exif_orientation
        kwargs["exif"] = exif
    image.save(buffer, fmt, **kwargs)
    return base64.b64encode(buffer.getvalue()).decode()


def upload(client, **kwargs):
    return client.post("/api/references", json={"image": encoded(**kwargs)}, headers=csrf(client))


def from_reference(client, reference_id, **body):
    payload = {"reference_id": reference_id, "prompt": "oil painting", "model": "wai", **body}
    return client.post("/api/generate/from-reference", json=payload, headers=csrf(client))


def other_user(client):
    password = make_user(client)
    client.post("/api/auth/logout", headers=csrf(client))
    client.post("/api/auth/login", json={"username": "other", "password": password})


def test_upload_stores_a_clean_png_and_reports_its_size(client):
    enable_auth(client)
    r = upload(client, size=(640, 480), fmt="JPEG")
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["width"], body["height"]) == (640, 480)
    image = client.get(f"/api/references/{body['id']}/image")
    assert image.status_code == 200 and image.headers["content-type"] == "image/png"
    assert image.headers["cache-control"] == "private, no-store"
    assert Image.open(io.BytesIO(image.content)).size == (640, 480)


def test_upload_applies_exif_rotation_and_drops_metadata(client):
    enable_auth(client)
    body = upload(client, size=(640, 480), exif_orientation=6).json()  # rotated 90 degrees
    assert (body["width"], body["height"]) == (480, 640)
    stored = Image.open(io.BytesIO(client.get(f"/api/references/{body['id']}/image").content))
    assert not stored.getexif()


def test_large_upload_is_downscaled_to_a_multiple_of_eight_within_budget(client):
    enable_auth(client)
    body = upload(client, size=(4000, 3000)).json()
    assert body["width"] * body["height"] <= 1536 * 1536
    assert body["width"] % 8 == 0 and body["height"] % 8 == 0
    assert abs(body["width"] / body["height"] - 4 / 3) < 0.02


@pytest.mark.parametrize("payload", ["not base64!", base64.b64encode(b"just text").decode(), ""])
def test_invalid_upload_is_rejected(client, payload):
    enable_auth(client)
    r = client.post("/api/references", json={"image": payload}, headers=csrf(client))
    assert r.status_code == 422


def test_upload_requires_login_and_csrf(client):
    enable_auth(client)
    assert client.post("/api/references", json={"image": encoded()}).status_code == 403
    client.post("/api/auth/logout", headers=csrf(client))
    assert client.post("/api/references", json={"image": encoded()}).status_code in (401, 403)
    assert client.get("/api/references/11111111-1111-4111-8111-111111111111/image").status_code == 401


def test_reference_is_owner_only(client):
    enable_auth(client)
    reference = upload(client).json()["id"]
    other_user(client)
    assert client.get(f"/api/references/{reference}/image").status_code == 404
    assert from_reference(client, reference).status_code == 404
    assert client.delete(f"/api/references/{reference}", headers=csrf(client)).status_code == 404


def test_from_reference_queues_img2img_at_the_reference_size(client):
    enable_auth(client)
    reference = upload(client, size=(640, 480)).json()["id"]
    r = from_reference(client, reference, denoise=0.6, seed=7, steps=30)
    assert r.status_code == 200, r.text
    jobs = client.get("/api/generations").json()
    job = next(j for j in jobs if j["id"] == r.json()["id"])
    assert job["kind"] == "img2img" and job["state"] == "waiting" and job["parent_job_id"] is None
    assert job["source_image"] == f"ref:{reference}"
    assert job["settings"]["width"] == 640 and job["settings"]["height"] == 480
    assert job["settings"]["denoise"] == 0.6 and job["settings"]["seed"] == 7
    assert job["settings"]["batch"] == 1 and job["settings"]["model"] == "wai"


def test_from_reference_validates_denoise_and_unknown_reference(client):
    enable_auth(client)
    reference = upload(client).json()["id"]
    assert from_reference(client, reference, denoise=0.95).status_code == 422
    assert from_reference(client, reference, denoise=0.1).status_code == 422
    assert from_reference(client, "11111111-1111-4111-8111-111111111111").status_code == 404


def test_reference_source_path_resolves_inside_the_references_dir(client):
    from backend import config
    from backend.services.comfyui import _source_path

    enable_auth(client)
    reference = upload(client).json()["id"]
    path = _source_path({"source_image": f"ref:{reference}"})
    assert path.parent == config.REFERENCES.resolve() and path.is_file()
    for hostile in ("ref:../studio.sqlite3", "ref:" + "a" * 5, f"ref:{reference}/../x"):
        with pytest.raises(ValueError):
            _source_path({"source_image": hostile})


def test_delete_removes_the_file_but_not_while_a_job_uses_it(client):
    enable_auth(client)
    reference = upload(client).json()["id"]
    job = from_reference(client, reference).json()["id"]
    assert client.delete(f"/api/references/{reference}", headers=csrf(client)).status_code == 409
    from backend.services.gallery import update_job
    update_job(job, "failed", error="test")
    assert client.delete(f"/api/references/{reference}", headers=csrf(client)).status_code == 200
    assert client.get(f"/api/references/{reference}/image").status_code == 404


def test_reference_quota_per_user(client):
    enable_auth(client)
    for _ in range(20):
        assert upload(client, size=(64 * 8, 64 * 8)).status_code == 200
    assert upload(client).status_code == 429
    other_user(client)
    assert upload(client).status_code == 200


def test_active_reference_jobs_are_limited_per_user(client):
    enable_auth(client)
    reference = upload(client).json()["id"]
    for _ in range(4):
        assert from_reference(client, reference).status_code == 200
    assert from_reference(client, reference).status_code == 429


def test_list_returns_only_own_references_newest_first_with_usage(client):
    enable_auth(client)
    first = upload(client, size=(640, 480)).json()["id"]
    second = upload(client, size=(480, 640)).json()["id"]
    from_reference(client, first)
    other_user(client)
    upload(client)
    mine = client.get("/api/references")
    assert mine.status_code == 200 and mine.headers["cache-control"] == "no-store"
    assert [item["id"] for item in mine.json()] == [mine.json()[0]["id"]]
    client.post("/api/auth/logout", headers=csrf(client))
    client.post("/api/auth/login", json={"username": "admin", "password": "test-admin-pw"})
    items = client.get("/api/references").json()
    assert [item["id"] for item in items] == [second, first]
    assert {item["id"]: item["in_use"] for item in items} == {first: True, second: False}
    assert set(items[0]) == {"id", "width", "height", "created", "in_use"}
