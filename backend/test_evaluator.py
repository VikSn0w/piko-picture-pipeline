"""Image Evaluator: persisted automatic reports, separate from user stars."""

import base64
import io
import json
import time
from uuid import uuid4

from PIL import Image

from backend.conftest import enable_auth

REPORT = {
    "scores": {"prompt_adherence": 8, "composition": 7, "lighting": 9, "color": 8,
               "detail": 6, "artifacts": 5, "coherence": 7},
    "overall": 7, "confidence": 0.65, "summary": "Good light, weak hands.",
    "issues": [{"category": "artifacts", "severity": "high", "description": "Six fingers on the left hand."}],
    "observations": {"people": 0, "anomalies": [], "mismatches": []},
}
URL = "/api/assisted/evaluations"


def completed_job(owner_username, size=(2048, 1536), rating=4):
    """A finished generation with a real PNG on disk, owned by `owner_username`."""
    import backend.auth as auth
    import backend.config as config

    job_id = str(uuid4())
    image = f"/images/{job_id}_0.png"
    Image.new("RGB", size, (30, 90, 160)).save(config.OUTPUT / f"{job_id}_0.png")
    settings = {"model": "wai", "prompt": "a lighthouse in a storm", "negative": "blurry", "width": size[0],
                "height": size[1], "steps": 25, "cfg": 6, "sampler": "euler", "scheduler": "normal",
                "seed": 1, "batch": 1}
    with auth.connect() as db:
        user = db.execute("SELECT id FROM users WHERE username=?", (owner_username,)).fetchone()
        db.execute("INSERT INTO generations (id, created, settings, state, images, user_id) VALUES (?,?,?,?,?,?)",
                   (job_id, time.time(), json.dumps(settings), "completed", json.dumps([image]), user["id"]))
        db.execute("INSERT INTO image_gallery (job_id, image, rating, updated) VALUES (?,?,?,?)",
                   (job_id, image, rating, time.time()))
    return job_id, image


def csrf(client):
    return {"x-csrf-token": client.cookies.get("pony_csrf")}


def fake_worker(monkeypatch, report=REPORT):
    from backend.services import prompt_worker

    calls = []

    async def evaluate(worker, renderer, payload):
        calls.append(payload)
        return report

    monkeypatch.setattr(prompt_worker, "evaluate", evaluate)
    return calls


def test_evaluator_disabled_by_default(client):
    enable_auth(client)
    job_id, image = completed_job("admin")
    assert client.post(URL, json={"job_id": job_id, "image": image}, headers=csrf(client)).status_code == 404
    caps = client.get("/api/assisted/capabilities").json()
    assert caps["image_evaluator"] == {"enabled": False, "api_version": 1, "maturity": "preview"}


def test_evaluation_is_persisted_and_does_not_touch_user_stars(client, monkeypatch):
    monkeypatch.setenv("PONY_ENABLE_IMAGE_EVALUATOR", "1")
    enable_auth(client)
    calls = fake_worker(monkeypatch)
    job_id, image = completed_job("admin")

    assert client.post(URL, json={"job_id": job_id, "image": image}).status_code == 403  # browser needs CSRF
    response = client.post(URL, json={"job_id": job_id, "image": image}, headers=csrf(client))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["overall"] == 7 and body["scores"]["artifacts"] == 5 and body["model"] == "Qwen3-VL-4B-Instruct"
    assert body["job_id"] == job_id and body["image"] == image and body["issues"][0]["severity"] == "high"

    # The worker gets the generation's own prompt and a downscaled JPEG, not the 2048px PNG.
    sent = calls[0]
    assert sent["prompt"] == "a lighthouse in a storm" and sent["negative"] == "blurry"
    preview = Image.open(io.BytesIO(base64.b64decode(sent["image_b64"])))
    assert preview.format == "JPEG" and max(preview.size) == 1024

    listed = client.get(URL, params={"job_id": job_id}).json()
    assert [e["id"] for e in listed] == [body["id"]]

    job = next(j for j in client.get("/api/generations").json() if j["id"] == job_id)
    assert job["gallery_meta"][image]["rating"] == 4  # automatic score never overwrites the user's stars


def test_evaluations_are_private_to_the_owner(client, monkeypatch):
    monkeypatch.setenv("PONY_ENABLE_IMAGE_EVALUATOR", "1")
    enable_auth(client)
    fake_worker(monkeypatch)
    r = client.post("/api/admin/users", json={"username": "alice", "role": "user"}, headers=csrf(client))
    alice_pw = r.json()["temporary_password"]
    job_id, image = completed_job("admin")
    assert client.post(URL, json={"job_id": job_id, "image": image}, headers=csrf(client)).status_code == 200

    client.post("/api/auth/logout", headers=csrf(client))
    client.post("/api/auth/login", json={"username": "alice", "password": alice_pw})
    assert client.post(URL, json={"job_id": job_id, "image": image}, headers=csrf(client)).status_code == 404
    assert client.get(URL, params={"job_id": job_id}).status_code == 404


def test_invalid_worker_report_is_rejected_and_not_saved(client, monkeypatch):
    monkeypatch.setenv("PONY_ENABLE_IMAGE_EVALUATOR", "1")
    enable_auth(client)
    fake_worker(monkeypatch, {**REPORT, "overall": 42})
    job_id, image = completed_job("admin")
    response = client.post(URL, json={"job_id": job_id, "image": image}, headers=csrf(client))
    assert response.status_code == 502
    assert client.get(URL, params={"job_id": job_id}).json() == []


# --- Calibration: the 4B model's scores must agree with its own observations ---------------

LENIENT = {  # the real report on two girls under "1girl, solo", with floating boots
    "observations": {"people": 2, "anomalies": ["detached boots floating at the bottom", "a third leg"],
                     "mismatches": ["standing on a street, not a rooftop"]},
    "scores": {"prompt_adherence": 9, "composition": 9, "lighting": 9, "color": 9, "detail": 9,
               "artifacts": 10, "coherence": 9},
    "overall": 9, "confidence": 0.95, "summary": "Two silver-haired girls under a clear umbrella.", "issues": [],
}
SOLO_PROMPT = "masterpiece, best quality, 1girl, solo, silver hair, holding clear umbrella, rooftop, rain"


def test_people_count_from_prompt_tags():
    from backend.services.evaluator import expected_people

    assert expected_people(SOLO_PROMPT) == 1
    assert expected_people("2girls, 1boy, park") == 3
    assert expected_people("no humans, lighthouse") == 0
    assert expected_people("score_9, 1boy, solo, knight") == 1
    assert expected_people("6+girls, crowd") is None  # "at least six": no exact check
    assert expected_people("a knight riding a horse at dawn") is None  # natural language: unknown


def test_wrong_people_count_caps_adherence_and_is_reported():
    from backend.services.evaluator import calibrate

    r = calibrate(LENIENT, SOLO_PROMPT)
    assert r["scores"]["prompt_adherence"] <= 4
    assert r["issues"][0] == {"category": "prompt_adherence", "severity": "high",
                              "description": "Prompt asks for 1 person, the image shows 2."}
    assert "observations" not in r  # internal: not part of the public report


def test_observed_anomalies_cap_artifacts_and_become_issues():
    from backend.services.evaluator import calibrate

    r = calibrate(LENIENT, SOLO_PROMPT)
    assert r["scores"]["artifacts"] <= 5 and r["scores"]["coherence"] <= 7
    described = [i["description"] for i in r["issues"]]
    assert "Detached boots floating at the bottom." in described and "A third leg." in described
    assert any(i["category"] == "prompt_adherence" and "rooftop" in i["description"] for i in r["issues"])


def test_overall_cannot_exceed_the_weakest_scores():
    from backend.services.evaluator import calibrate

    r = calibrate(LENIENT, SOLO_PROMPT)
    assert r["overall"] <= min(r["scores"].values()) + 2
    assert r["confidence"] <= 0.9  # self-reported, never presented as near-certain


def test_clean_observations_leave_a_good_report_alone():
    from backend.services.evaluator import calibrate

    clean = {**LENIENT, "observations": {"people": 1, "anomalies": [], "mismatches": []},
             "scores": {**LENIENT["scores"], "artifacts": 9}, "overall": 8, "confidence": 0.8}
    r = calibrate(clean, SOLO_PROMPT)
    assert r["scores"] == clean["scores"] and r["overall"] == 8 and r["issues"] == []


def test_worker_observations_are_calibrated_before_saving(client, monkeypatch):
    monkeypatch.setenv("PONY_ENABLE_IMAGE_EVALUATOR", "1")
    enable_auth(client)
    fake_worker(monkeypatch, LENIENT)
    job_id, image = completed_job("admin")
    import backend.auth as auth
    with auth.connect() as db:
        settings = json.loads(db.execute("SELECT settings FROM generations WHERE id=?", (job_id,)).fetchone()[0])
        db.execute("UPDATE generations SET settings=? WHERE id=?",
                   (json.dumps({**settings, "prompt": SOLO_PROMPT}), job_id))
    body = client.post(URL, json={"job_id": job_id, "image": image}, headers=csrf(client)).json()
    assert body["scores"]["prompt_adherence"] <= 4 and body["overall"] <= 6
    assert "observations" not in body
    assert client.get(URL, params={"job_id": job_id}).json()[0]["overall"] == body["overall"]
