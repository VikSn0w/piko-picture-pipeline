"""Photo editing with an instruction (Klein edit mode)."""

import json
from uuid import uuid4

import pytest
from fastapi import HTTPException

from backend.conftest import enable_auth
from backend.services.editing import output_size
from backend.test_evaluator import csrf
from backend.test_references import encoded, other_user
from backend.test_revisions import job_row


def stored_photo(client, size=(640, 800)):
    r = client.post("/api/references", json={"image": encoded(size)}, headers=csrf(client))
    assert r.status_code == 200, r.text
    return r.json()["id"]


def edit(client, ref, **body):
    return client.post("/api/edit", json={"reference_id": ref, "prompt": "Put her in a red jacket", **body},
                       headers=csrf(client))


def test_edit_creates_a_klein_job_at_the_photos_size():
    assert output_size(640, 800) == (640, 800)
    assert output_size(1010, 1010) == (1008, 1008)       # rounded to 16 px
    assert output_size(300, 400) == (512, 688)           # small photos are enlarged to 512 px on the short side
    with pytest.raises(HTTPException):
        output_size(1536, 300)                           # 5:1 would need more than 2048 px


def test_edit_job_settings(client):
    enable_auth(client)
    ref = stored_photo(client)
    r = edit(client, ref, seed=100)
    assert r.status_code == 200, r.text
    (job,) = r.json()
    s = json.loads(job_row(job["id"])["settings"])
    assert (s["model"], s["character"], s["edit"], s["seed"]) == ("klein", ref, True, 100)
    assert (s["width"], s["height"], s["steps"], s["cfg"], s["batch"]) == (640, 800, 4, 1.0, 1)
    assert s["negative"] == "" and s["prompt"] == "Put her in a red jacket"


def test_variations_are_separate_jobs_with_counting_seeds_in_one_batch(client):
    enable_auth(client)
    ref = stored_photo(client)
    jobs = edit(client, ref, variations=3, seed=10).json()
    assert [j["seed"] for j in jobs] == [10, 11, 12]
    rows = [job_row(j["id"]) for j in jobs]
    assert len({row["batch_id"] for row in rows}) == 1 and rows[0]["batch_id"]


def test_edit_is_for_the_callers_photo_only(client):
    enable_auth(client)
    ref = stored_photo(client)
    other_user(client)
    assert edit(client, ref).status_code == 404
    assert edit(client, str(uuid4())).status_code == 404


def test_edit_validation_and_tag(client):
    enable_auth(client)
    ref = stored_photo(client)
    assert edit(client, ref, variations=5).status_code == 422
    assert edit(client, ref, prompt="").status_code == 422
    assert client.post("/api/edit", json={"reference_id": ref, "prompt": "x", "model": "pony"},
                       headers=csrf(client)).status_code == 422
    (job,) = edit(client, ref).json()
    from backend.services.tags import derive_tags
    assert "type:edit" in derive_tags("generation", None, json.loads(job_row(job["id"])["settings"]))


def test_edit_graph_shows_the_photo_at_the_output_size():
    from backend.models import Generation
    from backend.services.comfyui import workflow

    s = Generation(model="klein", prompt="p", width=640, height=800, steps=4, cfg=1, sampler="euler",
                   scheduler="simple", seed=1, character=uuid4(), edit=True)
    g = workflow(s, "photo.png")
    assert g["41"]["inputs"]["megapixels"] == 0.512 and g["5"]["inputs"]["positive"] == ["43", 0]
    with pytest.raises(ValueError):  # an edit without the photo or on another model is refused
        Generation(model="klein", prompt="p", edit=True)
    with pytest.raises(ValueError):
        Generation(model="pony", prompt="p", edit=True, character=uuid4())


def test_the_photo_cannot_be_deleted_while_an_edit_uses_it(client):
    enable_auth(client)
    ref = stored_photo(client)
    edit(client, ref)
    assert client.delete(f"/api/references/{ref}", headers=csrf(client)).status_code == 409


def test_face_reference_is_stored_checked_and_chained(client):
    enable_auth(client)
    photo, face = stored_photo(client), stored_photo(client, (400, 400))
    (job,) = edit(client, photo, face_reference_id=face).json()
    assert json.loads(job_row(job["id"])["settings"])["face"] == face
    assert client.delete(f"/api/references/{face}", headers=csrf(client)).status_code == 409  # in use by the edit
    other_user(client)
    mine = stored_photo(client)
    assert edit(client, mine, face_reference_id=face).status_code == 404  # somebody else's face photo

    from backend.models import Generation
    from backend.services.comfyui import workflow

    s = Generation(model="klein", prompt="p", width=640, height=800, steps=4, cfg=1, sampler="euler", scheduler="simple",
                   seed=1, character=uuid4(), edit=True, face=uuid4())
    g = workflow(s, "photo.png", "face.png")
    assert g["43"]["inputs"]["conditioning"] == ["2", 0] and g["47"]["inputs"]["conditioning"] == ["43", 0]
    assert g["44"]["inputs"]["image"] == "face.png" and g["5"]["inputs"]["positive"] == ["47", 0]
    assert "47" not in workflow(s, "photo.png")  # no face image, no second reference
    with pytest.raises(ValueError):
        Generation(model="klein", prompt="p", character=uuid4(), face=uuid4())  # a face reference is for edits only
