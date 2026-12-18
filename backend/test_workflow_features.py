"""LoRAs, clip skip and the hires pass: graph shape, budget and API validation."""

import pytest

from backend.conftest import enable_auth
from backend.models import Generation, Hires, LoraUse
from backend.services import comfyui, loras
from backend.test_evaluator import csrf
from backend.test_generation_budget import generate


def refs_exist(graph):
    for node in graph.values():
        for value in node["inputs"].values():
            if isinstance(value, list) and len(value) == 2 and isinstance(value[0], str):
                assert value[0] in graph, value


def test_loras_chain_through_model_and_clip_before_the_encoders():
    g = comfyui.workflow(Generation(model="wai", prompt="x", seed=1, loras=[LoraUse(name="a.safetensors", weight=0.8),
                                                                             LoraUse(name="b.safetensors", weight=-0.5)]))
    assert g["30"]["inputs"] == {"model": ["1", 0], "clip": ["1", 1], "lora_name": "a.safetensors",
                                 "strength_model": 0.8, "strength_clip": 0.8}
    assert g["31"]["inputs"]["model"] == ["30", 0] and g["31"]["inputs"]["clip"] == ["30", 1]
    assert g["31"]["inputs"]["strength_model"] == -0.5
    assert g["5"]["inputs"]["model"] == ["31", 0]
    assert g["2"]["inputs"]["clip"] == g["3"]["inputs"]["clip"] == ["31", 1]
    refs_exist(g)


def test_clip_skip_default_per_model_and_override(monkeypatch):
    from backend import config
    monkeypatch.setitem(config.CLIP_SKIP_DEFAULT, "wai", 2)  # no current checkpoint has a default; the mechanism stays
    cyber = comfyui.workflow(Generation(model="wai", prompt="x", seed=1))
    assert cyber["19"]["inputs"] == {"clip": ["1", 1], "stop_at_clip_layer": -2}
    assert cyber["2"]["inputs"]["clip"] == ["19", 0]
    assert "19" not in comfyui.workflow(Generation(model="wai", prompt="x", seed=1, clip_skip=1))
    assert "19" not in comfyui.workflow(Generation(model="pony", prompt="x", seed=1))  # Pony keeps its old behaviour
    forced = comfyui.workflow(Generation(model="pony", prompt="x", seed=1, clip_skip=2, loras=[LoraUse(name="a.safetensors")]))
    assert forced["19"]["inputs"]["clip"] == ["30", 1]  # after the LoRAs
    refs_exist(forced)


def test_hires_adds_a_second_sampler_over_the_upscaled_latent():
    g = comfyui.workflow(Generation(model="lustify", prompt="x", seed=7, steps=30, cfg=3.5, sampler="dpmpp_2m_sde",
                                    scheduler="karras", hires=Hires(scale=1.5, denoise=0.4)))
    assert g["8"]["class_type"] == "LatentUpscaleBy" and g["8"]["inputs"]["scale_by"] == 1.5
    second = g["81"]["inputs"]
    assert second["latent_image"] == ["8", 0] and second["denoise"] == 0.4 and second["seed"] == 7
    assert second["steps"] == 30 and second["sampler_name"] == "dpmpp_2m_sde" and second["scheduler"] == "karras"
    assert second["model"] == g["5"]["inputs"]["model"] and second["positive"] == ["2", 0]
    assert g["6"]["inputs"]["samples"] == ["81", 0]
    assert "8" not in comfyui.workflow(Generation(model="lustify", prompt="x", seed=7))
    refs_exist(g)


def test_zimage_loras_sit_before_the_sampling_shift():
    g = comfyui.workflow(Generation(model="zimage", prompt="x", seed=1, steps=8, cfg=1, sampler="euler", scheduler="simple",
                                    loras=[LoraUse(name="rear.safetensors", weight=0.8)], clip_skip=2,
                                    hires=Hires()))
    assert g["30"]["inputs"]["model"] == ["1", 0] and g["30"]["inputs"]["clip"] == ["20", 0]
    assert g["22"]["inputs"]["model"] == ["30", 0] and g["5"]["inputs"]["model"] == ["22", 0]
    assert g["2"]["inputs"]["clip"] == ["30", 1] and "19" not in g  # clip skip is an SDXL notion
    assert g["81"]["inputs"]["model"] == ["22", 0]
    refs_exist(g)


def test_revisions_inherit_loras_and_clip_skip_from_the_source_settings():
    s = {"model": "wai", "prompt": "x", "negative": "", "seed": 1, "steps": 30, "cfg": 5, "sampler": "dpmpp_sde",
         "scheduler": "karras", "denoise": 0.5, "loras": [{"name": "a.safetensors", "weight": 0.6}], "clip_skip": 2}
    for mask in (None, "m.png"):
        g = comfyui.revision_workflow(s, "src.png", mask)
        assert g["30"]["inputs"]["lora_name"] == "a.safetensors" and g["19"]["inputs"]["clip"] == ["30", 1]
        assert g["5"]["inputs"]["model"] == ["30", 0]
        refs_exist(g)
    old = {k: v for k, v in s.items() if k not in ("loras", "clip_skip")} | {"model": "wai"}
    assert "30" not in comfyui.revision_workflow(old, "src.png", None)  # jobs saved before this feature


def test_progress_phases_for_the_hires_pass():
    assert comfyui.executing_phase("8") == "upscaling" and comfyui.executing_phase("81") == "sampling"


def test_hires_counts_towards_the_pixel_budget(client):
    enable_auth(client)
    assert generate(client, width=1024, height=1024, batch=1, hires={"scale": 1.5, "denoise": 0.4}).status_code == 200
    r = generate(client, width=1024, height=1024, batch=4, hires={"scale": 1.5, "denoise": 0.4})  # 9.4 MP
    assert r.status_code == 422 and "hires pass included" in r.json()["detail"]
    assert generate(client, hires={"scale": 3.0}).status_code == 422
    assert generate(client, clip_skip=3).status_code == 422


def test_lora_names_are_checked_against_comfyui(client, monkeypatch):
    enable_auth(client)

    async def available():
        return ["good.safetensors"]

    monkeypatch.setattr(loras, "available", available)
    ok = generate(client, loras=[{"name": "good.safetensors", "weight": 0.7}])
    assert ok.status_code == 200
    bad = generate(client, loras=[{"name": "missing.safetensors", "weight": 1}])
    assert bad.status_code == 422 and "missing.safetensors" in bad.json()["detail"]
    assert client.get("/api/loras").json() == {"loras": ["good.safetensors"]}
    batch = client.post("/api/generate/batch", json={"jobs": [{"prompt": "a", "loras": [{"name": "missing.safetensors"}]}]},
                        headers=csrf(client))
    assert batch.status_code == 422


@pytest.mark.parametrize("name", ["../x.safetensors", "a/b.safetensors", "x.ckpt", "", "x.safetensors\n"])
def test_lora_names_cannot_escape_the_folder(name):
    with pytest.raises(ValueError):
        LoraUse(name=name)


def _completed_job(user_id, name):
    """A completed job with one real image file in the output folder."""
    import json
    import time
    from uuid import uuid4

    from backend import config
    from backend.database import connect

    job_id = str(uuid4())
    image = f"/images/{name}.png"
    (config.OUTPUT / f"{name}.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    with connect() as db:
        db.execute("INSERT INTO generations (id, created, settings, state, images, user_id) VALUES (?,?,?,?,?,?)",
                   (job_id, time.time(), json.dumps({"model": "wai", "prompt": "x"}), "completed", json.dumps([image]), user_id))
    return job_id, image


def test_bulk_gallery_hide_show_delete_and_per_item_errors(client):
    from uuid import uuid4

    from backend import config
    from backend.database import connect

    enable_auth(client)
    with connect() as db:
        me = db.execute("SELECT id FROM users WHERE username=?", ("admin",)).fetchone()["id"]
    a, img_a = _completed_job(me, f"bulk-a-{uuid4()}")
    b, img_b = _completed_job(me, f"bulk-b-{uuid4()}")
    refs = [{"job_id": a, "image": img_a}, {"job_id": b, "image": img_b}]
    url, h = "/api/gallery/bulk", csrf(client)

    def hidden(job):
        with connect() as db:
            row = db.execute("SELECT hidden FROM image_gallery WHERE job_id=?", (job,)).fetchone()
        return bool(row and row["hidden"])

    r = client.post(url, json={"action": "hide", "items": refs}, headers=h).json()
    assert len(r["done"]) == 2 and not r["failed"] and hidden(a) and hidden(b)
    assert len(client.post(url, json={"action": "show", "items": refs[:1]}, headers=h).json()["done"]) == 1
    assert not hidden(a) and hidden(b)

    ghost = {"job_id": str(uuid4()), "image": "/images/nope.png"}
    r = client.post(url, json={"action": "delete", "items": [refs[0], ghost]}, headers=h).json()
    assert [x["job_id"] for x in r["done"]] == [a] and r["failed"][0]["job_id"] == ghost["job_id"]
    assert r["failed"][0]["error"] == "Image not found"
    assert not (config.OUTPUT / img_a.removeprefix("/images/")).exists()
    assert (config.OUTPUT / img_b.removeprefix("/images/")).exists()  # the other one is untouched


def test_bulk_gallery_validation_auth_and_ownership(client):
    from uuid import uuid4

    enable_auth(client)
    h = csrf(client)
    ref = {"job_id": str(uuid4()), "image": "/images/x.png"}
    assert client.post("/api/gallery/bulk", json={"action": "delete", "items": []}, headers=h).status_code == 422
    assert client.post("/api/gallery/bulk", json={"action": "delete", "items": [ref] * 101}, headers=h).status_code == 422
    assert client.post("/api/gallery/bulk", json={"action": "explode", "items": [ref]}, headers=h).status_code == 422
    assert client.post("/api/gallery/bulk", json={"action": "hide", "items": [ref]}).status_code in (401, 403)  # no CSRF
    other = client.post("/api/gallery/bulk", json={"action": "hide", "items": [ref]}, headers=h).json()
    assert other["done"] == [] and other["failed"][0]["error"] == "Image not found"  # someone else's id looks missing


def test_batch_progress_exists_only_while_the_batch_has_jobs_left(client):  # `client`: a throwaway database, never the real one
    import json
    import time
    from uuid import uuid4

    from backend import state
    from backend.database import connect
    from backend.services.gallery import batch_progress, update_job

    user, batch = str(uuid4()), str(uuid4())
    ids = [str(uuid4()) for _ in range(3)]
    with connect() as db:
        for i, job in enumerate(ids):
            db.execute("INSERT INTO generations (id, created, settings, state, batch_id, user_id) VALUES (?,?,?,?,?,?)",
                       (job, time.time() + i, json.dumps({"model": "wai", "prompt": "x"}), "waiting", batch, user))
    state.gpu_state["online"] = True

    first = batch_progress(user)
    assert (first["total"], first["finished"], first["completed"]) == (3, 0, 0) and first["id"] == batch
    update_job(ids[0], "completed", ["/images/a_0.png"])
    update_job(ids[1], "failed", error="boom")
    mid = batch_progress(user)
    assert (mid["finished"], mid["completed"], mid["failed"]) == (2, 1, 1)
    update_job(ids[2], "completed", ["/images/b_0.png"])
    assert batch_progress(user) is None            # all done: the progress bar must go away
    assert batch_progress(str(uuid4())) is None    # and a user without batches has none
