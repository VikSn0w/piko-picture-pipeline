"""Image Corrector, phase A: manual img2img / inpaint revisions as derived jobs."""

import asyncio
import base64
import io
import json

import httpx
from PIL import Image

from backend.conftest import enable_auth
from backend.test_evaluator import completed_job, csrf


def mask_b64(size=(2048, 1536), box=(100, 100, 400, 300), fill=255):
    mask = Image.new("L", size, 0)
    if box:
        mask.paste(fill, box)
    buffer = io.BytesIO()
    mask.save(buffer, "PNG")
    return base64.b64encode(buffer.getvalue()).decode()


def revise(client, job_id, **body):
    return client.post(f"/api/generations/{job_id}/revise", json=body, headers=csrf(client))


def job_row(job_id):
    import backend.auth as auth

    with auth.connect() as db:
        return db.execute("SELECT * FROM generations WHERE id=?", (job_id,)).fetchone()


def make_user(client, username="other"):
    """Create a regular user; returns its server-generated temporary password."""
    r = client.post("/api/admin/users", json={"username": username, "role": "user"}, headers=csrf(client))
    assert r.status_code == 200, r.text
    return r.json()["temporary_password"]


def test_img2img_creates_derived_waiting_job(client):
    enable_auth(client)
    job_id, image = completed_job("admin")

    r = revise(client, job_id, image=image, mode="img2img", denoise=0.45, prompt="a lighthouse at dawn")
    assert r.status_code == 200, r.text
    row = job_row(r.json()["id"])
    settings = json.loads(row["settings"])
    assert (row["kind"], row["state"], row["parent_job_id"]) == ("img2img", "waiting", job_id)
    assert row["source_image"] == image.removeprefix("/images/")
    assert row["mask_image"] is None
    assert settings["denoise"] == 0.45 and settings["prompt"] == "a lighthouse at dawn"
    assert settings["negative"] == "blurry"  # inherited from the source
    assert (settings["width"], settings["height"], settings["batch"]) == (2048, 1536, 1)
    assert isinstance(r.json()["seed"], int)


def test_revision_negative_overrides_or_clears_the_source_negative(client):
    enable_auth(client)
    job_id, image = completed_job("admin")
    custom = revise(client, job_id, image=image, mode="img2img", negative="extra fingers, text").json()["id"]
    cleared = revise(client, job_id, image=image, mode="img2img", negative="").json()["id"]
    assert json.loads(job_row(custom)["settings"])["negative"] == "extra fingers, text"
    assert json.loads(job_row(cleared)["settings"])["negative"] == ""


def test_revision_requires_owner_and_csrf(client):
    enable_auth(client)
    make_user(client)
    job_id, image = completed_job("other")
    assert revise(client, job_id, image=image, mode="img2img").status_code == 404
    mine, my_image = completed_job("admin")
    r = client.post(f"/api/generations/{mine}/revise", json={"image": my_image, "mode": "img2img"})
    assert r.status_code == 403


def test_img2img_denoise_is_capped(client):
    enable_auth(client)
    job_id, image = completed_job("admin")
    assert revise(client, job_id, image=image, mode="img2img", denoise=0.95).status_code == 422
    assert revise(client, job_id, image=image, mode="img2img", denoise=0.1).status_code == 422


def test_inpaint_validates_and_stores_mask(client):
    import backend.config as config

    enable_auth(client)
    job_id, image = completed_job("admin")
    assert revise(client, job_id, image=image, mode="inpaint").status_code == 422
    assert revise(client, job_id, image=image, mode="inpaint", mask=mask_b64(size=(1024, 1024))).status_code == 422
    assert revise(client, job_id, image=image, mode="inpaint", mask=mask_b64(box=None)).status_code == 422
    assert revise(client, job_id, image=image, mode="inpaint", mask="not base64!").status_code == 422
    assert revise(client, job_id, image=image, mode="img2img", mask=mask_b64()).status_code == 422

    r = revise(client, job_id, image=image, mode="inpaint", mask=mask_b64(), denoise=1.0)
    assert r.status_code == 200, r.text
    row = job_row(r.json()["id"])
    assert row["kind"] == "inpaint"
    stored = config.MASKS / row["mask_image"]
    with Image.open(stored) as mask:
        assert mask.mode == "L" and mask.size == (2048, 1536)
        assert mask.getpixel((200, 200)) == 255 and mask.getpixel((10, 10)) == 0
    assert not (config.OUTPUT / row["mask_image"]).exists()  # masks are not served as gallery images


def test_large_source_rejected(client):
    enable_auth(client)
    job_id, image = completed_job("admin", size=(4096, 3072))
    r = revise(client, job_id, image=image, mode="img2img")
    assert r.status_code == 422 and "too large" in r.json()["detail"]


def complete(job_id):
    import backend.auth as auth
    import backend.config as config

    image = f"/images/{job_id}_0.png"
    Image.new("RGB", (2048, 1536)).save(config.OUTPUT / f"{job_id}_0.png")
    with auth.connect() as db:
        db.execute("UPDATE generations SET state='completed', images=? WHERE id=?", (json.dumps([image]), job_id))
    return image


def test_revision_depth_is_limited(client):
    enable_auth(client)
    job_id, image = completed_job("admin")
    for _ in range(5):
        r = revise(client, job_id, image=image, mode="img2img")
        assert r.status_code == 200, r.text
        job_id = r.json()["id"]
        image = complete(job_id)
    r = revise(client, job_id, image=image, mode="img2img")
    assert r.status_code == 409 and "depth" in r.json()["detail"]


def test_active_revisions_per_user_are_limited(client):
    enable_auth(client)
    job_id, image = completed_job("admin")
    for _ in range(4):
        assert revise(client, job_id, image=image, mode="img2img").status_code == 200
    assert revise(client, job_id, image=image, mode="img2img").status_code == 429


def test_revision_tree_is_owner_scoped(client):
    enable_auth(client)
    root, image = completed_job("admin")
    first = revise(client, root, image=image, mode="img2img").json()["id"]
    first_image = complete(first)
    second = revise(client, first, image=first_image, mode="img2img").json()["id"]
    sibling = revise(client, root, image=image, mode="inpaint", mask=mask_b64()).json()["id"]

    r = client.get(f"/api/generations/{second}/revisions")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["root"] == root
    by_id = {item["id"]: item for item in body["items"]}
    assert set(by_id) == {root, first, second, sibling}
    assert by_id[second]["parent_job_id"] == first and by_id[root]["parent_job_id"] is None
    assert "mask_image" not in by_id[sibling]

    password = make_user(client)
    client.post("/api/auth/logout", headers=csrf(client))
    client.post("/api/auth/login", json={"username": "other", "password": password})
    assert client.get(f"/api/generations/{second}/revisions").status_code == 404


def test_cannot_delete_source_of_active_revision(client):
    enable_auth(client)
    job_id, image = completed_job("admin")
    assert revise(client, job_id, image=image, mode="img2img").status_code == 200
    r = client.post(f"/api/generations/{job_id}/gallery", json={"image": image, "delete": True}, headers=csrf(client))
    assert r.status_code == 409


def node(graph, class_type):
    found = [n for n in graph.values() if n["class_type"] == class_type]
    assert len(found) == 1, f"{class_type}: {len(found)}"
    return found[0]


def test_inpaint_workflow_preserves_unmasked_pixels():
    from backend.services.comfyui import revision_workflow

    settings = {"model": "pony", "prompt": "p", "negative": "n", "seed": 7, "steps": 20, "cfg": 6,
                "sampler": "euler", "scheduler": "karras", "denoise": 0.8, "mask_grow": 8, "mask_feather": 6}
    graph = revision_workflow(settings, "src.png", "mask.png")
    sampler = node(graph, "KSampler")["inputs"]
    assert sampler["denoise"] == 0.8 and sampler["seed"] == 7
    composite = node(graph, "ImageCompositeMasked")["inputs"]
    load = [k for k, n in graph.items() if n["class_type"] == "LoadImage"]
    assert composite["destination"] == [load[0], 0]  # original pixels are the base layer
    assert graph[composite["mask"][0]]["class_type"] == "ImageBlur"
    assert node(graph, "LoadImageMask")["inputs"] == {"image": "mask.png", "channel": "red"}
    assert graph[sampler["latent_image"][0]]["class_type"] == "SetLatentNoiseMask"
    assert graph["7"]["inputs"]["images"] == [composite_key(graph), 0]


def composite_key(graph):
    return next(k for k, n in graph.items() if n["class_type"] == "ImageCompositeMasked")


def test_inpaint_workflow_respects_comfyui_ranges_for_every_feather():
    """ImageBlur: blur_radius 1..31, sigma 0.1..10 (from ComfyUI /object_info)."""
    from backend.models import RevisionRequest
    from backend.services.comfyui import revision_workflow

    limit = RevisionRequest.model_fields["mask_feather"].metadata
    max_feather = next(m.le for m in limit if hasattr(m, "le"))
    for feather in range(0, max_feather + 1):
        settings = {"model": "pony", "prompt": "p", "negative": "", "seed": 1, "steps": 20, "cfg": 6,
                    "sampler": "euler", "scheduler": "normal", "denoise": 0.7, "mask_grow": 64,
                    "mask_feather": feather}
        blur = [n for n in revision_workflow(settings, "s.png", "m.png").values() if n["class_type"] == "ImageBlur"]
        if feather == 0:
            assert not blur
            continue
        inputs = blur[0]["inputs"]
        assert 1 <= inputs["blur_radius"] <= 31 and 0.1 <= inputs["sigma"] <= 10, (feather, inputs)


def test_img2img_workflow_has_no_mask_nodes():
    from backend.services.comfyui import revision_workflow

    settings = {"model": "wai", "prompt": "p", "negative": "", "seed": 1, "steps": 25, "cfg": 5,
                "sampler": "euler", "scheduler": "normal", "denoise": 0.5}
    graph = revision_workflow(settings, "src.png", None)
    classes = {n["class_type"] for n in graph.values()}
    assert not classes & {"LoadImageMask", "SetLatentNoiseMask", "ImageCompositeMasked"}
    assert graph[node(graph, "KSampler")["inputs"]["latent_image"][0]]["class_type"] == "VAEEncode"


def test_dispatch_uploads_source_and_mask(client):
    import backend.config as config
    from backend.services import comfyui

    enable_auth(client)
    job_id, image = completed_job("admin")
    new_id = revise(client, job_id, image=image, mode="inpaint", mask=mask_b64()).json()["id"]
    uploads, prompts = [], []

    def handler(request: httpx.Request):
        if request.url.path == "/upload/image":
            name = request.content.split(b'filename="')[1].split(b'"')[0].decode()
            uploads.append(name)
            return httpx.Response(200, json={"name": name, "subfolder": "", "type": "input"})
        if request.url.path == "/prompt":
            prompts.append(json.loads(request.content)["prompt"])
            return httpx.Response(200, json={"prompt_id": "6f1c1c1e-0000-4000-8000-000000000001"})
        return httpx.Response(404)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url=config.COMFY) as c:
            await comfyui.dispatch(c, job_row(new_id))

    asyncio.run(run())
    assert uploads == [f"studio_{new_id}.png", f"studio_{new_id}_mask.png"]
    graph = prompts[0]
    assert node(graph, "LoadImage")["inputs"]["image"] == uploads[0]
    assert node(graph, "LoadImageMask")["inputs"]["image"] == uploads[1]
    assert graph["7"]["inputs"]["filename_prefix"] == "PonyStudio_" + new_id
    assert job_row(new_id)["state"] == "queued"
