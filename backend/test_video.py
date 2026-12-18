"""Image to video: the request, the size rules, the graph, and the MP4 + poster a finished job leaves behind."""

import asyncio
import io
import json
from uuid import uuid4

import httpx
import pytest
from PIL import Image

from backend import config
from backend.conftest import enable_auth
from backend.database import connect
from backend.services import trash, video
from backend.services.comfyui import build_video, collect
from backend.test_evaluator import completed_job, csrf
from backend.test_references import other_user
from backend.test_revisions import job_row


@pytest.fixture(autouse=True)
def video_on(monkeypatch):
    monkeypatch.setenv("PONY_ENABLE_VIDEO", "1")


def animate(client, job_id, image, **body):
    return client.post(f"/api/generations/{job_id}/animate", json={"image": image, **body}, headers=csrf(client))


def test_sizes_keep_the_aspect_ratio_and_are_valid_for_the_model():
    for (w, h) in [(1024, 1536), (1536, 1024), (1024, 1024), (832, 1216), (2048, 512), (512, 2048)]:
        for quality in ("standard", "high"):
            vw, vh = video.video_size(w, h, quality)
            assert vw % 32 == 0 and vh % 32 == 0 and min(vw, vh) >= video.MIN_SIDE
            assert vw * vh <= video.AREA["high"] * 1.05
    assert video.video_size(1024, 1536, "standard") == (480, 704) or video.video_size(1024, 1536, "standard")[0] < video.video_size(1024, 1536, "standard")[1]
    assert video.video_size(1024, 1024, "high")[0] == video.video_size(1024, 1024, "high")[1]


def test_frames_follow_the_4n_plus_1_rule():
    assert [video.frames(s) for s in (2, 3, 4, 5)] == [33, 49, 65, 81]
    assert all((video.frames(s) - 1) % 4 == 0 for s in range(2, 6))


def test_a_video_job_is_queued_from_a_still_with_the_motion_prompt(client):
    enable_auth(client)
    job_id, image = completed_job("admin", size=(1024, 1536))
    r = animate(client, job_id, image, prompt="She turns her head and smiles", seconds=3, seed=9)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["seed"] == 9 and body["frames"] == 49
    row = job_row(body["id"])
    s = json.loads(row["settings"])
    assert (row["kind"], row["state"], row["parent_job_id"]) == ("video", "waiting", job_id)
    assert s["prompt"] == "She turns her head and smiles" and s["fps"] == 16 and s["seconds"] == 3
    assert s["width"] % 32 == 0 and s["width"] < s["height"]
    tags = client.get("/api/generations").json()
    assert any("type:video" in job["tags"] for job in tags)


def test_without_a_prompt_the_pictures_own_description_is_used(client):
    enable_auth(client)
    job_id, image = completed_job("admin")
    body = animate(client, job_id, image).json()
    assert json.loads(job_row(body["id"])["settings"])["prompt"].startswith("a lighthouse in a storm")


def test_the_feature_is_off_without_the_flag_and_validates_input(client, monkeypatch):
    enable_auth(client)
    job_id, image = completed_job("admin")
    assert animate(client, job_id, image, seconds=1).status_code == 422
    assert animate(client, job_id, image, seconds=6).status_code == 422
    assert animate(client, job_id, image, quality="ultra").status_code == 422
    assert animate(client, job_id, image, variations=4).status_code == 422
    assert animate(client, job_id, image, extra=1).status_code == 422
    monkeypatch.delenv("PONY_ENABLE_VIDEO")
    assert animate(client, job_id, image).status_code == 404


def test_only_the_owner_can_animate_and_the_active_limit_applies(client):
    enable_auth(client)
    job_id, image = completed_job("admin")
    for _ in range(video.MAX_ACTIVE_PER_USER):
        assert animate(client, job_id, image).status_code == 200
    assert animate(client, job_id, image).status_code == 429
    assert animate(client, job_id, image, variations=2).status_code == 429
    other_user(client)
    assert animate(client, job_id, image).status_code == 404


def test_a_video_cannot_itself_be_revised_upscaled_or_animated(client):
    enable_auth(client)
    job_id, _ = completed_job("admin")
    clip = f"/images/{job_id}_0.mp4"
    (config.OUTPUT / f"{job_id}_0.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42")
    with connect() as db:
        db.execute("UPDATE generations SET images=? WHERE id=?", (json.dumps([clip]), job_id))
    assert animate(client, job_id, clip).status_code == 422
    r = client.post(f"/api/generations/{job_id}/upscale", json={"image": clip, "scale": 2}, headers=csrf(client))
    assert r.status_code == 422
    r = client.post(f"/api/generations/{job_id}/revise", json={"image": clip, "mode": "img2img"}, headers=csrf(client))
    assert r.status_code == 422


def test_the_graph_saves_the_video_as_node_7_and_the_first_frame_as_node_8(client):
    enable_auth(client)
    job_id, image = completed_job("admin")
    new_id = animate(client, job_id, image, seconds=2).json()["id"]
    row = job_row(new_id)

    async def run():
        def handler(request):
            assert request.url.path == "/upload/image"
            return httpx.Response(200, json={"name": "studio.png"})
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://x") as c:
            return await build_video(c, row)
    graph = asyncio.run(run())
    assert graph["7"]["class_type"] == "SaveVideo" and graph["8"]["class_type"] == "SaveImage"
    assert graph["10"]["inputs"]["length"] == 33 and graph["10"]["inputs"]["start_image"] == ["4", 0]
    assert graph["20"]["inputs"]["unet_name"] == video.UNET_HIGH and graph["21"]["inputs"]["unet_name"] == video.UNET_LOW
    high, low = graph["11"]["inputs"], graph["26"]["inputs"]
    assert (high["start_at_step"], high["end_at_step"], high["add_noise"]) == (0, video.RECIPES["fast"]["split"], "enable")  # high-noise expert first
    assert (low["start_at_step"], low["add_noise"], low["latent_image"]) == (video.RECIPES["fast"]["split"], "disable", ["11", 0])  # then the low-noise one
    assert graph["24"]["inputs"]["model"] == ["22", 0] and graph["22"]["inputs"]["model"] == ["20", 0]
    assert graph["13"]["inputs"]["fps"] == 16.0 and graph["12"]["inputs"]["samples"] == ["26", 0]


def test_a_finished_video_leaves_an_mp4_and_a_poster_that_serves_as_thumbnail(client):
    enable_auth(client)
    job_id, image = completed_job("admin", size=(960, 640))
    new_id = animate(client, job_id, image).json()["id"]
    remote = str(uuid4())
    with connect() as db:
        db.execute("UPDATE generations SET state='running', remote_id=? WHERE id=?", (remote, new_id))
        row = db.execute("SELECT * FROM generations WHERE id=?", (new_id,)).fetchone()
    still = io.BytesIO()
    Image.new("RGB", (480, 320), "green").save(still, "PNG")

    def comfy(request):
        if request.url.path == f"/history/{remote}":
            return httpx.Response(200, json={remote: {"outputs": {
                "7": {"images": [{"filename": "clip.mp4", "subfolder": "video", "type": "output"}], "animated": [True]},
                "8": {"images": [{"filename": "poster.png", "subfolder": "video", "type": "output"}]}}}})
        assert request.url.path == "/view"
        return httpx.Response(200, content=b"\x00\x00\x00\x18ftypmp42" if request.url.params["filename"].endswith("mp4") else still.getvalue())

    async def finish():
        async with httpx.AsyncClient(transport=httpx.MockTransport(comfy)) as c:
            await collect(c, row, set(), set(), None)
    asyncio.run(finish())
    assert (config.OUTPUT / f"{new_id}_0.mp4").is_file() and (config.OUTPUT / f"{new_id}_poster.png").is_file()
    clip = f"/images/{new_id}_0.mp4"
    assert job_row(new_id)["state"] == "completed" and json.loads(job_row(new_id)["images"]) == [clip]
    assert client.get(clip).status_code == 200                                                  # owner can play it
    assert client.get(f"/api/generations/{new_id}/thumbnail", params={"image": clip}).status_code == 200
    other_user(client)
    assert client.get(clip).status_code == 404


def test_deleting_a_video_forever_removes_its_poster_too(client):
    enable_auth(client)
    job_id, image = completed_job("admin")
    clip_name = f"{job_id}_0.mp4"
    (config.OUTPUT / clip_name).write_bytes(b"\x00")
    poster = config.OUTPUT / f"{job_id}_poster.png"
    poster.write_bytes(b"png")
    clip = f"/images/{clip_name}"
    with connect() as db:
        db.execute("UPDATE generations SET images=? WHERE id=?", (json.dumps([clip]), job_id))
    r = client.post(f"/api/generations/{job_id}/gallery", json={"image": clip, "delete": True}, headers=csrf(client))
    assert r.status_code == 200, r.text
    assert (config.TRASH / clip_name).is_file() and poster.is_file()          # restorable: the poster stays for now
    trash.delete_forever(next(u for u in [job_row(job_id)["user_id"]]), job_id, clip)
    assert not (config.TRASH / clip_name).exists() and not poster.exists()


def graph_for(client, **body):
    enable_auth(client)
    job_id, image = completed_job("admin")
    new_id = animate(client, job_id, image, **body).json()["id"]
    row = job_row(new_id)

    async def run():
        def handler(request):
            return httpx.Response(200, json={"name": "studio.png"})
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://x") as c:
            return await build_video(c, row)
    return asyncio.run(run()), json.loads(row["settings"])


def test_max_quality_runs_without_the_loras_at_20_steps(client):
    graph, s = graph_for(client, quality="max", seconds=2)
    assert (s["steps"], s["split"], s["cfg"], s["lora"]) == (20, 7, 3.5, False)
    assert "22" not in graph and "23" not in graph
    assert graph["24"]["inputs"]["model"] == ["20", 0] and graph["25"]["inputs"]["model"] == ["21", 0]
    assert graph["11"]["inputs"]["end_at_step"] == 7 and graph["26"]["inputs"]["start_at_step"] == 7 and graph["11"]["inputs"]["steps"] == 20
    assert (s["width"], s["height"]) == video.video_size(1024, 1536, "max") or s["width"] * s["height"] <= video.AREA["max"] * 1.05


def test_fast_qualities_use_the_loras_and_the_file_is_reencoded_at_the_set_crf(client):
    graph, s = graph_for(client, quality="high", seconds=2)
    assert s["lora"] is True and graph["22"]["inputs"]["lora_name"] == video.LORA_HIGH
    save = graph["7"]["inputs"]
    assert save["format.codec"] == "h264" and save["format.codec.encoding"] == "re-encode" and save["format.codec.encoding.crf"] == float(video.CRF)


def test_smooth_motion_doubles_the_frames_with_rife(client, monkeypatch):
    async def available():
        return True
    monkeypatch.setattr(video, "interpolation_available", available)
    graph, s = graph_for(client, smooth=True, seconds=2)
    assert (s["fps"], s["generated_frames"], s["frames"]) == (32, 33, 65)
    assert graph["31"]["inputs"]["multiplier"] == 2 and graph["31"]["inputs"]["images"] == ["12", 0]
    assert graph["13"]["inputs"]["images"] == ["31", 0] and graph["13"]["inputs"]["fps"] == 32.0 and graph["10"]["inputs"]["length"] == 33
    graph, s = graph_for(client, seconds=2)
    assert "31" not in graph and s["fps"] == 16 and s["frames"] == 33


def test_smooth_is_refused_when_the_interpolation_model_is_missing(client, monkeypatch):
    async def missing():
        return False
    monkeypatch.setattr(video, "interpolation_available", missing)
    enable_auth(client)
    job_id, image = completed_job("admin")
    assert animate(client, job_id, image, smooth=True).status_code == 422
    assert animate(client, job_id, image).status_code == 200


def test_variations_make_separate_jobs_with_counting_seeds(client):
    enable_auth(client)
    job_id, image = completed_job("admin")
    body = animate(client, job_id, image, variations=3, seed=10).json()
    assert [j["seed"] for j in body["jobs"]] == [10, 11, 12] and body["id"] == body["jobs"][0]["id"]
    assert len({j["id"] for j in body["jobs"]}) == 3
