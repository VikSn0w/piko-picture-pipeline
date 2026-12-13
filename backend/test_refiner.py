"""Evaluator -> Prompter: tag-level prompt fixes proposed from an evaluation. Preview only."""

import pytest

from backend.conftest import enable_auth
from backend.services import refiner
from backend.test_evaluator import REPORT, completed_job, csrf
from backend.test_revisions import make_user

URL = "/api/assisted/prompt-refinements"
DRAFT = {"remove": ["rooftop"], "add_positive": ["city street", "wet pavement"], "add_negative": ["extra fingers"],
         "notes": "The image shows a street, so the setting is changed."}


# --- deterministic edit application ------------------------------------------------------------

def test_edits_remove_only_existing_tags_and_add_new_ones():
    result = refiner.apply_edits(
        "masterpiece, best quality, 1girl, Rooftop, rain, wet_pavement", "blurry, lowres",
        {"remove": ["rooftop", "castle"], "add_positive": ["city street", "WET PAVEMENT", "rain"],
         "add_negative": ["extra fingers", "blurry"]})
    assert result["positive_prompt"] == "masterpiece, best quality, 1girl, rain, wet_pavement, city street"
    assert result["negative_prompt"] == "blurry, lowres, extra fingers"
    assert result["removed"] == ["Rooftop"]
    assert result["added_positive"] == ["city street"] and result["added_negative"] == ["extra fingers"]


@pytest.mark.parametrize("tag", ["score_9", "source_anime", "rating_safe", "masterpiece", "best quality", "1girl"])
def test_protected_tags_are_never_removed(tag):
    result = refiner.apply_edits(f"{tag}, rain", "", {"remove": [tag], "add_positive": [], "add_negative": []})
    assert result["positive_prompt"].split(", ")[0] == tag and result["removed"] == []


@pytest.mark.parametrize("tag", ["score_9", "rating_explicit", "source_pony", "nsfw", "nude"])
def test_quality_and_explicit_tags_are_never_added(tag):
    result = refiner.apply_edits("1girl, rain", "", {"remove": [], "add_positive": [tag], "add_negative": []})
    assert result["positive_prompt"] == "1girl, rain" and result["added_positive"] == []


def test_edits_stay_within_prompt_limits():
    long = ", ".join(f"tag{i}" for i in range(900))[:3990]
    result = refiner.apply_edits(long, "", {"remove": [], "add_positive": ["a very long additional tag"] * 3,
                                            "add_negative": []})
    assert len(result["positive_prompt"]) <= 4000


# --- endpoint ----------------------------------------------------------------------------------

def enable(monkeypatch):
    monkeypatch.setenv("PONY_ENABLE_PROMPT_WORKER", "1")
    monkeypatch.setenv("PONY_ENABLE_IMAGE_EVALUATOR", "1")


def fake_refiner(monkeypatch, draft=DRAFT):
    from backend.services import prompt_worker

    calls = []

    async def refine(worker, renderer, payload):
        calls.append(payload)
        return draft

    monkeypatch.setattr(prompt_worker, "refine", refine)
    return calls


def evaluated_job(client, monkeypatch, report=None):
    from backend.services import prompt_worker

    async def evaluate(worker, renderer, payload):
        return report or REPORT

    monkeypatch.setattr(prompt_worker, "evaluate", evaluate)
    job_id, image = completed_job("admin")
    r = client.post("/api/assisted/evaluations", json={"job_id": job_id, "image": image}, headers=csrf(client))
    assert r.status_code == 200, r.text
    return job_id, image, r.json()["id"]


def refine(client, job_id, image):
    return client.post(URL, json={"job_id": job_id, "image": image}, headers=csrf(client))


def test_refiner_needs_both_features(client, monkeypatch):
    enable_auth(client)
    job_id, image = completed_job("admin")
    assert refine(client, job_id, image).status_code == 404
    monkeypatch.setenv("PONY_ENABLE_IMAGE_EVALUATOR", "1")
    assert refine(client, job_id, image).status_code == 404
    assert client.get("/api/assisted/capabilities").json()["prompt_refiner"]["enabled"] is False
    monkeypatch.setenv("PONY_ENABLE_PROMPT_WORKER", "1")
    assert client.get("/api/assisted/capabilities").json()["prompt_refiner"]["enabled"] is True


def test_refinement_is_a_preview_built_from_the_latest_evaluation(client, monkeypatch):
    enable(monkeypatch)
    enable_auth(client)
    calls = fake_refiner(monkeypatch)
    job_id, image, evaluation_id = evaluated_job(client, monkeypatch)
    before = len(client.get("/api/generations").json())

    assert client.post(URL, json={"job_id": job_id, "image": image}).status_code == 403  # CSRF
    r = refine(client, job_id, image)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["evaluation_id"] == evaluation_id
    assert body["negative_prompt"] == "blurry, extra fingers"
    assert body["positive_prompt"] == "a lighthouse in a storm, city street, wet pavement"
    assert body["added_positive"] == ["city street", "wet pavement"] and body["removed"] == []
    assert r.headers["cache-control"] == "no-store"

    sent = calls[0]
    assert sent["prompt"] == "a lighthouse in a storm" and sent["negative"] == "blurry" and sent["model"] == "wai"
    assert any("Six fingers" in finding for finding in sent["findings"])
    assert len(client.get("/api/generations").json()) == before  # nothing is ever queued


def test_refinement_requires_an_evaluation_with_issues(client, monkeypatch):
    enable(monkeypatch)
    enable_auth(client)
    fake_refiner(monkeypatch)
    job_id, image = completed_job("admin")
    assert refine(client, job_id, image).status_code == 409  # evaluate first

    clean = {**REPORT, "issues": [], "scores": {k: 9 for k in REPORT["scores"]}, "overall": 9}
    job_id, image, _ = evaluated_job(client, monkeypatch, clean)
    assert refine(client, job_id, image).status_code == 422


@pytest.mark.parametrize("draft", [
    {**DRAFT, "add_positive": ["x"] * 7},
    {**DRAFT, "remove": ["a", "b", "c"]},
    {**DRAFT, "remove": "rooftop"},
    {**DRAFT, "extra": 1},
    {"remove": [], "add_positive": [], "add_negative": [], "notes": "nothing to change"},
])
def test_invalid_or_empty_worker_output_is_a_502(client, monkeypatch, draft):
    enable(monkeypatch)
    enable_auth(client)
    fake_refiner(monkeypatch, draft)
    job_id, image, _ = evaluated_job(client, monkeypatch)
    assert refine(client, job_id, image).status_code == 502


def test_refinement_is_owner_scoped(client, monkeypatch):
    enable(monkeypatch)
    enable_auth(client)
    fake_refiner(monkeypatch)
    job_id, image, _ = evaluated_job(client, monkeypatch)
    password = make_user(client)
    client.post("/api/auth/logout", headers=csrf(client))
    client.post("/api/auth/login", json={"username": "other", "password": password})
    assert refine(client, job_id, image).status_code == 404
