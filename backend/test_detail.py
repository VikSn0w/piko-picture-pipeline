"""Detail pass: boxes from the mask, the crop/repaint/paste graph, and the revision wiring."""

import json

from PIL import Image

from backend.conftest import enable_auth
from backend.services.detail import MAX_BOXES, MIN_BOX, detail_boxes, working_size
from backend.test_evaluator import completed_job
from backend.test_revisions import job_row, mask_b64, revise


def mask_with(size, *boxes):
    mask = Image.new("L", size, 0)
    for box in boxes:
        mask.paste(255, box)
    return mask


def inside(box, size):
    x, y, w, h = box
    return x >= 0 and y >= 0 and x + w <= size[0] and y + h <= size[1] and w > 0 and h > 0


def test_one_area_gets_one_padded_box_that_contains_it():
    size = (1024, 1536)
    (box,) = detail_boxes(mask_with(size, (400, 300, 520, 460)))
    assert inside(box, size)
    assert box[0] < 400 and box[1] < 300 and box[0] + box[2] > 520 and box[1] + box[3] > 460  # context on every side


def test_distant_areas_stay_separate_and_near_ones_merge():
    size = (1024, 1536)
    two = detail_boxes(mask_with(size, (100, 900, 220, 1000), (700, 900, 820, 1000)))
    assert len(two) == 2 and all(inside(b, size) for b in two)
    near = detail_boxes(mask_with(size, (400, 300, 480, 380), (500, 300, 580, 380)))
    assert len(near) == 1


def test_never_more_than_the_box_limit_and_every_area_stays_covered():
    size = (1536, 1536)
    areas = [(60 + 300 * (i % 5), 60 + 700 * (i // 5), 120 + 300 * (i % 5), 140 + 700 * (i // 5)) for i in range(8)]
    boxes = detail_boxes(mask_with(size, *areas))
    assert 1 <= len(boxes) <= MAX_BOXES
    for ax0, ay0, ax1, ay1 in areas:
        assert any(b[0] <= ax0 and b[1] <= ay0 and b[0] + b[2] >= ax1 and b[1] + b[3] >= ay1 for b in boxes)


def test_boxes_at_the_border_stay_inside_and_are_not_too_thin():
    size = (800, 600)
    for area in [(0, 0, 40, 40), (760, 560, 800, 600), (0, 280, 30, 300)]:
        (box,) = detail_boxes(mask_with(size, area))
        assert inside(box, size) and min(box[2], box[3]) >= min(MIN_BOX, *size)


def test_working_size_enlarges_small_crops_in_multiples_of_eight():
    assert working_size((0, 0, 256, 256)) == (1024, 1024)
    tw, th = working_size((0, 0, 300, 220))
    assert tw % 8 == 0 and th % 8 == 0 and max(tw, th) >= 1000
    assert working_size((0, 0, 1500, 1200)) == (1504, 1200)  # large crops are not shrunk


def test_detail_graph_repaints_every_box_and_pastes_back_in_a_chain():
    from backend.services.comfyui import revision_workflow

    boxes = [[100, 200, 300, 280], [600, 900, 260, 260]]
    s = {"model": "pony", "prompt": "p", "negative": "n", "seed": 7, "steps": 20, "cfg": 6, "sampler": "euler",
         "scheduler": "karras", "denoise": 0.45, "mask_grow": 8, "mask_feather": 6, "detail_boxes": boxes}
    graph = revision_workflow(s, "src.png", "mask.png")
    samplers = [n for n in graph.values() if n["class_type"] == "KSampler"]
    assert len(samplers) == 2 and all(n["inputs"]["denoise"] == 0.45 for n in samplers)
    for i, (x, y, w, h) in enumerate(boxes):
        crop = graph[f"d{i}_crop"]["inputs"]
        assert (crop["x"], crop["y"], crop["width"], crop["height"]) == (x, y, w, h)
        up = graph[f"d{i}_up"]["inputs"]
        assert max(up["width"], up["height"]) >= 1000 and up["width"] % 8 == 0
        down = graph[f"d{i}_down"]["inputs"]
        assert (down["width"], down["height"]) == (w, h)  # pasted back at the original size
        paste = graph[f"d{i}_paste"]["inputs"]
        assert (paste["x"], paste["y"]) == (x, y)
    assert graph["d0_crop"]["inputs"]["image"] == ["10", 0]  # the first box starts from the original pixels
    assert graph["d1_crop"]["inputs"]["image"] == ["d0_paste", 0]
    assert graph["7"]["inputs"]["images"] == ["d1_paste", 0]


def test_detail_revision_stores_the_boxes_and_a_gentle_default_strength(client):
    enable_auth(client)
    job_id, image = completed_job("admin")
    r = revise(client, job_id, image=image, mode="inpaint", detail=True, mask=mask_b64())
    assert r.status_code == 200, r.text
    row = job_row(r.json()["id"])
    settings = json.loads(row["settings"])
    assert row["kind"] == "inpaint" and settings["denoise"] == 0.45
    assert settings["detail_boxes"] and all(len(b) == 4 for b in settings["detail_boxes"])
    plain = revise(client, job_id, image=image, mode="inpaint", mask=mask_b64())
    assert "detail_boxes" not in json.loads(job_row(plain.json()["id"])["settings"])  # off by default


def test_detail_needs_inpaint_mode(client):
    enable_auth(client)
    job_id, image = completed_job("admin")
    assert revise(client, job_id, image=image, mode="img2img", detail=True).status_code == 422
