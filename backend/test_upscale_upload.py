"""Stand-alone upscale of an image the user gives."""

import base64
import io
import json

import pytest
from PIL import Image

from backend import config
from backend.conftest import enable_auth
from backend.database import connect
from backend.services import comfyui, uploads
from backend.services.gallery import update_job
from backend.test_evaluator import csrf
from backend.test_references import encoded, other_user


def upscale(client, scale=2, name="", **kwargs):
    return client.post("/api/upscale", json={"image": encoded(**kwargs), "scale": scale, "name": name}, headers=csrf(client))


def row(job_id):
    with connect() as db:
        return db.execute("SELECT * FROM generations WHERE id=?", (job_id,)).fetchone()


def test_upload_creates_an_upscale_job_at_the_requested_size(client):
    enable_auth(client)
    r = upscale(client, scale=4, size=(320, 200), name="holiday photo.JPG")
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["width"], body["height"]) == (1280, 800)
    job = row(body["id"])
    settings = json.loads(job["settings"])
    assert (job["kind"], job["state"], job["scale"]) == ("upscale", "waiting", 4)
    assert job["source_image"] == f"up:{body['id']}" and (config.UPLOADS / f"{body['id']}.png").is_file()
    assert (settings["width"], settings["height"], settings["model"]) == (1280, 800, "upscale")
    assert settings["prompt"] == "Uploaded image: holiday photo"
    # The stored copy is the original size, not downscaled, and carries no metadata.
    with Image.open(config.UPLOADS / f"{body['id']}.png") as stored:
        assert stored.size == (320, 200) and not stored.info.get("exif")


def test_the_job_reads_its_input_through_the_workflow_source_path(client):
    enable_auth(client)
    job_id = upscale(client, size=(200, 100)).json()["id"]
    assert comfyui._source_path(row(job_id)) == (config.UPLOADS / f"{job_id}.png").resolve()


def test_exif_rotation_is_applied_and_alpha_is_dropped(client):
    enable_auth(client)
    r = upscale(client, size=(300, 100), exif_orientation=6)  # rotated 90 degrees: 100 x 300
    assert (r.json()["width"], r.json()["height"]) == (200, 600)
    buffer = io.BytesIO()
    Image.new("RGBA", (64, 64), (255, 0, 0, 0)).save(buffer, "PNG")
    r = client.post("/api/upscale", json={"image": base64.b64encode(buffer.getvalue()).decode()}, headers=csrf(client))
    assert r.status_code == 200
    with Image.open(config.UPLOADS / f"{r.json()['id']}.png") as stored:
        assert stored.mode == "RGB"


@pytest.mark.parametrize(("kwargs", "words"), [
    ({"size": (1600, 1400)}, "too large"),        # 2.24 MP: native 4x would pass 32 MP
    ({"size": (10, 200)}, "too small"),
])
def test_size_limits_are_explained(client, kwargs, words):
    enable_auth(client)
    r = upscale(client, **kwargs)
    assert r.status_code == 422 and words in r.json()["detail"]


def test_the_limit_is_the_gallery_upscale_limit(client):
    enable_auth(client)
    assert upscale(client, size=(1448, 1448)).status_code == 200   # 2.096 MP * 16 = 33.5 MP, just inside
    assert upscale(client, size=(1449, 1449)).status_code == 422


@pytest.mark.parametrize("body", [
    {"image": "not base64!!"}, {"image": base64.b64encode(b"plain text").decode()},
    {"image": "x", "scale": 3}, {"image": "x", "scale": 8}, {"image": "x", "extra": 1}, {"image": ""},
])
def test_invalid_requests_are_rejected(client, body):
    enable_auth(client)
    assert client.post("/api/upscale", json=body, headers=csrf(client)).status_code == 422


def test_gif_is_refused(client):
    enable_auth(client)
    buffer = io.BytesIO()
    Image.new("RGB", (64, 64)).save(buffer, "GIF")
    r = client.post("/api/upscale", json={"image": base64.b64encode(buffer.getvalue()).decode()}, headers=csrf(client))
    assert r.status_code == 422 and "PNG, JPEG or WebP" in r.json()["detail"]


def test_requires_login_and_csrf(client):
    enable_auth(client)
    assert client.post("/api/upscale", json={"image": encoded()}).status_code in (401, 403)   # no CSRF header
    client.post("/api/auth/logout", headers=csrf(client))
    assert client.post("/api/upscale", json={"image": encoded()}, headers={"X-CSRF-Token": "x"}).status_code in (401, 403)


def test_at_most_a_few_uploads_wait_at_once(client):
    enable_auth(client)
    for _ in range(uploads.MAX_ACTIVE_PER_USER):
        assert upscale(client, size=(64, 64)).status_code == 200
    r = upscale(client, size=(64, 64))
    assert r.status_code == 429


def test_the_input_is_deleted_when_the_job_ends_but_not_before(client):
    enable_auth(client)
    ids = [upscale(client, size=(64, 64)).json()["id"] for _ in range(3)]
    update_job(ids[0], "running")
    assert (config.UPLOADS / f"{ids[0]}.png").is_file()
    update_job(ids[0], "completed", ["/images/x_0.png"])
    update_job(ids[1], "failed", error="boom")
    assert not (config.UPLOADS / f"{ids[0]}.png").exists() and not (config.UPLOADS / f"{ids[1]}.png").exists()
    assert (config.UPLOADS / f"{ids[2]}.png").is_file()
    update_job(ids[2], "uncertain")          # may still be retried by hand: keep the input
    assert (config.UPLOADS / f"{ids[2]}.png").is_file()


def test_a_finished_upscale_shows_up_in_the_gallery_history_with_its_tags(client):
    enable_auth(client)
    job_id = upscale(client, size=(64, 64)).json()["id"]
    update_job(job_id, "completed", [f"/images/{job_id}_0.png"])
    items = client.get("/api/generations/history").json()["items"]
    item = next(i for i in items if i["id"] == job_id)
    assert item["kind"] == "upscale" and "type:upscale" in item["tags"] and "content:nsfw" not in item["tags"]


def test_another_user_cannot_see_or_use_the_upload(client):
    enable_auth(client)
    job_id = upscale(client, size=(64, 64)).json()["id"]
    other_user(client)
    assert job_id not in [j["id"] for j in client.get("/api/generations").json()]
    assert job_id not in [i["id"] for i in client.get("/api/generations/history").json()["items"]]
