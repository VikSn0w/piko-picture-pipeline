"""Character reference (FLUX.2 klein edit reference): validation, ownership, graph and deletion guard."""

import json

from backend.conftest import enable_auth
from backend.test_evaluator import csrf
from backend.test_references import encoded, other_user
from backend.test_revisions import job_row


def make_reference(client):
    r = client.post("/api/references", json={"image": encoded((640, 800))}, headers=csrf(client))
    assert r.status_code == 200, r.text
    return r.json()["id"]


def generate(client, **body):
    payload = {"model": "klein", "prompt": "The same woman in a kitchen", "width": 1024, "height": 1536, "steps": 4,
               "cfg": 1, "sampler": "euler", "scheduler": "simple", **body}
    return client.post("/api/generate", json=payload, headers=csrf(client))


def test_character_job_stores_the_reference_and_is_tagged(client):
    enable_auth(client)
    ref = make_reference(client)
    r = generate(client, character=ref)
    assert r.status_code == 200, r.text
    row = job_row(r.json()[0]["id"] if isinstance(r.json(), list) else r.json()["id"])
    assert json.loads(row["settings"])["character"] == ref


def test_character_is_for_klein_only(client):
    enable_auth(client)
    ref = make_reference(client)
    assert generate(client, model="lustify10", steps=8, character=ref).status_code == 422


def test_character_must_be_the_callers_own_reference(client):
    enable_auth(client)
    ref = make_reference(client)
    other_user(client)
    assert generate(client, character=ref).status_code == 404
    from uuid import uuid4
    assert generate(client, character=str(uuid4())).status_code == 404


def test_character_graph_adds_the_reference_to_the_positive_conditioning_only():
    from backend.models import Generation
    from backend.services.comfyui import workflow

    s = Generation(model="klein", prompt="p", width=1024, height=1536, steps=4, cfg=1, sampler="euler",
                   scheduler="simple", seed=1)
    plain = workflow(s)
    assert "43" not in plain and plain["5"]["inputs"]["positive"] == ["2", 0]
    graph = workflow(s, "char.png")
    assert graph["40"]["inputs"]["image"] == "char.png"
    assert graph["43"]["class_type"] == "ReferenceLatent" and graph["43"]["inputs"]["conditioning"] == ["2", 0]
    assert graph["42"]["inputs"]["vae"] == ["21", 0]  # the Flux 2 VAE of Klein
    assert graph["5"]["inputs"]["positive"] == ["43", 0] and graph["5"]["inputs"]["negative"] == ["3", 0]
    assert graph["41"]["inputs"]["megapixels"] == 1.0 and graph["41"]["inputs"]["resolution_steps"] == 16


def test_reference_in_use_by_a_character_job_cannot_be_deleted(client):
    enable_auth(client)
    ref = make_reference(client)
    assert generate(client, character=ref).status_code == 200
    listed = client.get("/api/references").json()
    assert [r["in_use"] for r in listed if r["id"] == ref] == [True]
    assert client.delete(f"/api/references/{ref}", headers=csrf(client)).status_code == 409
