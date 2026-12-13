"""Upscale + detail: tile layout, the refine graph, and the two ways to ask for it."""

import json

import pytest

from backend.conftest import enable_auth
from backend.services.tiles import MAX_REFINE_PIXELS, OVERLAP, TILE, tile_grid
from backend.test_evaluator import completed_job, csrf
from backend.test_references import encoded
from backend.test_revisions import job_row


def covered(tiles, width, height):
    """Every pixel of the image lies in at least one tile (up to the 7 px the VAE block size can leave at an edge)."""
    xs = sorted({0, *[t[0] for t in tiles], *[t[0] + t[2] for t in tiles]})
    return all(any(t[0] <= x0 and x1 <= t[0] + t[2] for t in tiles if t[1] <= 0 < t[1] + t[3]) for x0, x1 in zip(xs, xs[1:])
               if x0 < width - 8) and max(t[0] + t[2] for t in tiles) >= width - 7 and max(t[1] + t[3] for t in tiles) >= height - 7


@pytest.mark.parametrize("size", [(512, 512), (1024, 1024), (1100, 700), (2048, 3072), (4000, 3000), (4096, 4096)])
def test_tiles_cover_the_image_inside_its_bounds_with_enough_overlap(size):
    width, height = size
    tiles = tile_grid(width, height)
    assert covered(tiles, width, height)
    for x, y, w, h, left, top in tiles:
        assert w % 8 == 0 and h % 8 == 0 and 0 < w <= TILE and 0 < h <= TILE
        assert x >= 0 and y >= 0 and x + w <= width and y + h <= height
        assert (left > 0) == (x > 0) and (top > 0) == (y > 0) and left <= OVERLAP and top <= OVERLAP
    xs = sorted({t[0] for t in tiles})
    assert all(b - a <= TILE - OVERLAP for a, b in zip(xs, xs[1:]))  # neighbours overlap by at least OVERLAP
    assert len(tiles) <= 25


def test_small_images_are_a_single_tile_without_feather():
    assert tile_grid(640, 480) == [(0, 0, 640, 480, 0, 0)]


def test_refine_graph_is_a_chain_of_tiles_on_top_of_the_upscale():
    import asyncio

    from backend.services.comfyui import upscale_workflow
    from backend.services.tiles import refine_settings

    class Client:  # upload_input is not part of what is being checked
        pass

    from backend.services import comfyui

    async def fake_upload(client, path, name, content_type="image/png"):
        return name

    original, comfyui.upload_input = comfyui.upload_input, fake_upload
    original_source = comfyui._source_path
    comfyui._source_path = lambda row: "unused"
    try:
        r = refine_settings(2048, 3072, None, None, None)
        row = {"id": "j", "scale": 4, "source_image": "x.png",
               "settings": json.dumps({"width": 2048, "height": 3072, "refine": r})}
        graph = asyncio.run(upscale_workflow(Client(), row))
    finally:
        comfyui.upload_input, comfyui._source_path = original, original_source
    tiles = r["tiles"]
    samplers = [n for n in graph.values() if n["class_type"] == "KSampler"]
    assert len(samplers) == len(tiles) > 1 and all(n["inputs"]["denoise"] == r["denoise"] for n in samplers)
    assert graph["t0_crop"]["inputs"]["image"] == ["3", 0]  # first tile starts from the RealESRGAN output
    assert graph["t1_crop"]["inputs"]["image"] == ["t0_paste", 0]
    assert graph["7"]["inputs"]["images"] == [f"t{len(tiles) - 1}_paste", 0]
    assert "t0_fade" not in graph and "t1_fade" in graph   # only tiles with an earlier neighbour fade in
    # the checkpoint nodes are namespaced, so they cannot clash with the upscaler's own "1", "2", "3"
    assert graph["1"]["class_type"] == "LoadImage" and graph["r_1"]["class_type"] in ("UNETLoader", "CheckpointLoaderSimple")
    assert graph[tiles and "t0_sample"]["inputs"]["model"][0].startswith("r_")


def gallery_upscale(client, job_id, image, **body):
    return client.post(f"/api/generations/{job_id}/upscale", json={"image": image, **body}, headers=csrf(client))


def test_gallery_upscale_with_refine_stores_the_tiles_and_model(client):
    enable_auth(client)
    job_id, image = completed_job("admin", size=(1024, 768))
    r = gallery_upscale(client, job_id, image, scale=2, refine=True, refine_strength=0.3)
    assert r.status_code == 200, r.text
    refine = json.loads(job_row(r.json()["id"])["settings"])["refine"]
    # the source job was made with wai: the same model and its own prompt are used for the tiles
    assert refine["denoise"] == 0.3 and refine["tiles"] and refine["model"] == "wai"
    assert refine["prompt"] == "a lighthouse in a storm" and refine["negative"] == "blurry"
    other = gallery_upscale(client, job_id, image, scale=2, refine=True, refine_model="lustify")
    mixed = json.loads(job_row(other.json()["id"])["settings"])["refine"]
    assert mixed["model"] == "lustify" and mixed["prompt"] != "a lighthouse in a storm"  # another model: generic prompt
    distilled = gallery_upscale(client, job_id, image, scale=2, refine=True, refine_model="lustify10")
    assert distilled.status_code == 422  # few-step models leave blotches at refine strengths
    plain = gallery_upscale(client, job_id, image, scale=2)
    assert "refine" not in json.loads(job_row(plain.json()["id"])["settings"])  # off unless asked
    assert gallery_upscale(client, job_id, image, scale=4, refine=True).status_code == 200  # 4096x3072 = 12.6 MP


def test_upload_upscale_with_refine_uses_the_default_model_and_rejects_bad_ones(client):
    enable_auth(client)
    ok = client.post("/api/upscale", json={"image": encoded((640, 480)), "scale": 2, "refine": True}, headers=csrf(client))
    assert ok.status_code == 200, ok.text
    refine = json.loads(job_row(ok.json()["id"])["settings"])["refine"]
    assert refine["model"] == "lustify" and refine["tiles"] and refine["denoise"] == 0.25
    bad = client.post("/api/upscale", json={"image": encoded((640, 480)), "refine": True, "refine_model": "nope"}, headers=csrf(client))
    assert bad.status_code == 422
    weak = client.post("/api/upscale", json={"image": encoded((640, 480)), "refine": True, "refine_strength": 0.05}, headers=csrf(client))
    assert weak.status_code == 422


def test_refine_is_refused_for_results_over_the_limit(client):
    from backend.services.tiles import refine_settings
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as caught:
        refine_settings(5000, 4000, None, None, None)
    assert caught.value.status_code == 422 and 5000 * 4000 > MAX_REFINE_PIXELS
