"""
Auth + multi-user isolation tests for Pony Studio.

Fixtures (throwaway DB, no GPU traffic) live in backend/conftest.py.
Run with: .venv/bin/pytest backend/test_auth.py -v
"""

import pytest

from backend.conftest import ADMIN_PW as _ADMIN_PW
from backend.conftest import enable_auth as _enable_auth


def test_assisted_capabilities_report_configuration_without_contacting_workers(client, monkeypatch):
    import httpx

    async def unexpected_request(*args, **kwargs):
        pytest.fail("Capability discovery must not contact a worker")

    monkeypatch.setattr(httpx.AsyncClient, "send", unexpected_request)
    path = "/api/assisted/capabilities"
    monkeypatch.setenv("PONY_ENABLE_PROMPT_WORKER", "1")
    response = client.get(path)
    assert response.status_code == 200
    assert response.json()["prompt_generator"]["enabled"] is False

    _enable_auth(client)
    monkeypatch.delenv("PONY_ENABLE_PROMPT_WORKER")
    assert client.get(path).json()["prompt_generator"]["enabled"] is False
    monkeypatch.setenv("PONY_ENABLE_PROMPT_WORKER", "1")
    response = client.get(path)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {
        "schema_version": 1,
        "prompt_generator": {"enabled": True, "api_version": 1, "maturity": "preview"},
        "image_evaluator": {"enabled": False, "api_version": 1, "maturity": "preview"},
        "image_masker": {"enabled": False, "api_version": 1, "maturity": "preview"},
        "prompt_refiner": {"enabled": False, "api_version": 1, "maturity": "preview"},
        "auto_fix": {"enabled": False, "api_version": 1, "maturity": "preview"},
        "video": {"enabled": False, "api_version": 1, "maturity": "preview"},
    }
    client.cookies.clear()
    assert client.get(path).status_code == 401


def test_assisted_prompts_disabled_by_default(client, monkeypatch):
    monkeypatch.delenv("PONY_ENABLE_PROMPT_WORKER", raising=False)
    response = client.post("/api/assisted/prompts", json={"description": "A castle"})
    assert response.status_code == 404
    assert response.json()["detail"] == "Prompt Generator disabled"


def test_assisted_prompt_requires_browser_csrf_and_never_enqueues(client, monkeypatch):
    from backend.services import prompt_worker

    monkeypatch.setenv("PONY_ENABLE_PROMPT_WORKER", "1")
    _enable_auth(client)
    calls = []

    async def propose(worker, renderer, payload):
        calls.append(payload)
        assert str(worker.base_url) == "http://127.0.0.1:18189/"
        return {
            "female": 0, "male": 0, "subjects": ["castle"], "details": [], "action": [], "setting": ["hill"],
            "time_weather": ["dusk"], "framing": ["wide shot"], "lighting": ["warm lighting"], "medium": "",
            "style": "anime", "aspect": "square", "avoid": ["blur"], "alt_lighting": ["moonlight"],
            "alt_framing": ["from below"], "notes": "",
        }

    monkeypatch.setattr(prompt_worker, "propose", propose)
    url = "/api/assisted/prompts"
    brief = {"description": " A castle ", "model": "pony"}
    assert client.post(url, json=brief).status_code == 403
    headers = {"x-csrf-token": client.cookies.get("pony_csrf")}
    assert client.post(url, json={"description": "  "}, headers=headers).status_code == 422
    assert not calls
    response = client.post(url, json=brief, headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    # Composed for the checkpoint by Pony Studio, not by the language model.
    assert body["positive_prompt"] == ("score_9, score_8_up, score_7_up, score_6_up, score_5_up, score_4_up, "
                                       "no humans, castle, hill, dusk, wide shot, warm lighting, "
                                       "source_anime, rating_safe")
    assert body["negative_prompt"].startswith("blur")
    assert body["suggested_params"] == {"steps": 25, "cfg": 6.0, "sampler": "euler_ancestral",
                                        "scheduler": "normal", "width": 1024, "height": 1024}
    wai = client.post(url, json={**brief, "model": "wai"}, headers=headers).json()
    assert wai["positive_prompt"] == ("no humans, castle, hill, dusk, wide shot, warm lighting, "
                                      "masterpiece, best quality, amazing quality")
    assert wai["negative_prompt"].startswith("bad quality, worst quality")
    calls.clear()
    assert response.headers["cache-control"] == "no-store"
    response = client.post(url, json=brief, headers=headers)
    assert calls == [{"description": "A castle", "model": "pony", "safe": True}]
    assert client.get("/api/generations").json() == []
    token_response = client.post("/api/auth/tokens", json={"username": "admin", "password": _ADMIN_PW})
    assert token_response.status_code == 200
    token = token_response.json()["token"]
    client.cookies.clear()
    assert client.post(url, json=brief, headers={"Authorization": "Bearer invalid"}).status_code == 401
    assert client.post(url, json=brief, headers={"Authorization": f"Bearer {token}"}).status_code == 200


def test_assisted_prompt_rejects_malformed_worker_response(client, monkeypatch):
    from backend.services import prompt_worker

    monkeypatch.setenv("PONY_ENABLE_PROMPT_WORKER", "1")
    _enable_auth(client)

    async def propose(*_args):
        return {"raw_model_output": "private model trace"}

    monkeypatch.setattr(prompt_worker, "propose", propose)
    response = client.post(
        "/api/assisted/prompts", json={"description": "A castle"},
        headers={"x-csrf-token": client.cookies.get("pony_csrf")},
    )
    assert response.status_code == 502
    assert "private model trace" not in response.text


def test_bootstrap_creates_admin(client):
    import backend.auth as auth
    with auth.connect() as db:
        row = db.execute("SELECT username, role FROM users WHERE username='admin'").fetchone()
    assert row["role"] == "admin"


def test_login_wrong_password_rejected(client):
    r = client.post("/api/auth/login", json={"username": "admin", "password": "wrong"})
    assert r.status_code == 401


def test_login_correct_password_sets_cookie(client):
    r = client.post("/api/auth/login", json={"username": "admin", "password": _ADMIN_PW})
    assert r.status_code == 200
    assert "pony_session" in r.cookies
    assert "pony_csrf" in r.cookies


def test_rate_limiting_login(client):
    for _ in range(5):
        client.post("/api/auth/login", json={"username": "admin", "password": "wrong"})
    r = client.post("/api/auth/login", json={"username": "admin", "password": "wrong"})
    assert r.status_code == 429


def test_disabled_before_enabling_everything_is_admin(client):
    # auth_enabled defaults to false: generate works with no login at all,
    # and is silently attributed to the bootstrap admin (back-compat mode).
    r = client.post("/api/generate", json={"prompt": "a cat"})
    assert r.status_code == 200
    job_id = r.json()["id"]

    import backend.auth as auth
    with auth.connect() as db:
        row = db.execute("SELECT user_id FROM generations WHERE id=?", (job_id,)).fetchone()
        admin = db.execute("SELECT id FROM users WHERE username='admin'").fetchone()
    assert row["user_id"] == admin["id"]


def test_two_user_isolation(client):
    _enable_auth(client)

    # Admin creates a second, regular user.
    csrf = client.cookies.get("pony_csrf")
    r = client.post("/api/admin/users", json={"username": "alice", "role": "user"},
                     headers={"x-csrf-token": csrf})
    assert r.status_code == 200, r.text
    alice_temp_password = r.json()["temporary_password"]

    client.post("/api/auth/logout")

    # Admin, logged out, cannot read anything without a session.
    r = client.get("/api/generations")
    assert r.status_code == 401

    # Alice logs in.
    r = client.post("/api/auth/login", json={"username": "alice", "password": alice_temp_password})
    assert r.status_code == 200
    alice_csrf = client.cookies.get("pony_csrf")

    # Alice creates a job.
    r = client.post("/api/generate", json={"prompt": "alice's secret prompt"},
                     headers={"x-csrf-token": alice_csrf})
    assert r.status_code == 200
    alice_job = r.json()["id"]

    # Alice sees her own job.
    r = client.get("/api/generations")
    assert r.status_code == 200
    assert any(j["id"] == alice_job for j in r.json())

    client.post("/api/auth/logout")

    # Admin logs back in and must NOT see Alice's job.
    r = client.post("/api/auth/login", json={"username": "admin", "password": _ADMIN_PW})
    assert r.status_code == 200
    r = client.get("/api/generations")
    assert r.status_code == 200
    assert all(j["id"] != alice_job for j in r.json())

    # Admin directly requesting Alice's job via the gallery/upscale
    # endpoints must get a 404, not Alice's data (IDOR check).
    admin_csrf = client.cookies.get("pony_csrf")
    r = client.post(f"/api/generations/{alice_job}/gallery",
                     json={"image": "/images/does-not-matter.png", "rating": 5},
                     headers={"x-csrf-token": admin_csrf})
    assert r.status_code == 404


def test_csrf_required_when_auth_enabled(client):
    _enable_auth(client)
    # No x-csrf-token header -> rejected even with a valid session cookie.
    r = client.post("/api/generate", json={"prompt": "no csrf token"})
    assert r.status_code == 403


def test_disabled_account_cannot_login(client):
    _enable_auth(client)
    csrf = client.cookies.get("pony_csrf")
    r = client.post("/api/admin/users", json={"username": "bob", "role": "user"},
                     headers={"x-csrf-token": csrf})
    bob_id = r.json()["id"]
    bob_pw = r.json()["temporary_password"]

    r = client.patch(f"/api/admin/users/{bob_id}/disabled", json={"disabled": True},
                      headers={"x-csrf-token": csrf})
    assert r.status_code == 200

    client.post("/api/auth/logout")
    r = client.post("/api/auth/login", json={"username": "bob", "password": bob_pw})
    assert r.status_code == 403


def test_path_traversal_on_image_serving_blocked(client):
    r = client.get("/images/../../../../etc/passwd")
    assert r.status_code in (400, 404)


def test_generations_history_is_paginated_and_excludes_active(client):
    import sqlite3
    import time
    from uuid import uuid4

    import backend.config as pony_config

    r = client.post("/api/auth/login", json={"username": "admin", "password": _ADMIN_PW})
    assert r.status_code == 200

    # Seed 3 terminal jobs directly (bypassing the queue worker/ComfyUI,
    # not needed to exercise pagination) plus 1 still-active job.
    db = sqlite3.connect(pony_config.DB)
    try:
        for i, state_ in enumerate(["completed", "completed", "failed"]):
            db.execute(
                "INSERT INTO generations (id, created, settings, state, user_id) "
                "VALUES (?, ?, '{}', ?, (SELECT id FROM users WHERE username='admin'))",
                (str(uuid4()), time.time() + i, state_)
            )

        db.execute(
            "INSERT INTO generations (id, created, settings, state, user_id) "
            "VALUES (?, ?, '{}', 'running', (SELECT id FROM users WHERE username='admin'))",
            (str(uuid4()), time.time() + 10)
        )
        db.commit()
    finally:
        db.close()

    r = client.get("/api/generations/history?limit=2&offset=0")
    assert r.status_code == 200
    page1 = r.json()
    assert page1["total"] == 3  # the running job must NOT be counted
    assert len(page1["items"]) == 2
    assert all(item["state"] != "running" for item in page1["items"])

    r = client.get("/api/generations/history?limit=2&offset=2")
    page2 = r.json()
    assert len(page2["items"]) == 1

    # The active job must show up in the live WS snapshot endpoint instead.
    r = client.get("/api/generations")
    assert any(j["state"] == "running" for j in r.json())


def test_native_token_login_and_isolation(client):
    _enable_auth(client)
    client.post("/api/auth/logout")

    # No prior cookie session needed: credentials go straight to /tokens.
    r = client.post("/api/auth/tokens", json={
        "username": "admin", "password": _ADMIN_PW, "device_name": "iPhone (test)"
    })
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["user"]["username"] == "admin"
    token = body["token"]

    # Bearer auth works without any cookie at all.
    r = client.get("/api/generations", headers={"authorization": f"Bearer {token}"})
    assert r.status_code == 200

    # Bearer auth is CSRF-exempt: no x-csrf-token header needed to write.
    r = client.post("/api/generate", json={"prompt": "from ios"},
                     headers={"authorization": f"Bearer {token}"})
    assert r.status_code == 200, r.text

    # A garbage/expired token is rejected, not silently treated as anonymous.
    r = client.get("/api/generations", headers={"authorization": "Bearer not-a-real-token"})
    assert r.status_code == 401

    # Listing tokens shows the device, never the raw token value again.
    r = client.get("/api/auth/tokens", headers={"authorization": f"Bearer {token}"})
    tokens = r.json()
    assert any(t["device_name"] == "iPhone (test)" for t in tokens)
    assert "token" not in tokens[0] and "token_hash" not in tokens[0]

    # Revoking it immediately invalidates it for further requests.
    token_id = tokens[0]["id"]
    r = client.delete(f"/api/auth/tokens/{token_id}", headers={"authorization": f"Bearer {token}"})
    assert r.status_code == 200

    r = client.get("/api/generations", headers={"authorization": f"Bearer {token}"})
    assert r.status_code == 401


def test_native_token_disabled_on_account_disable(client):
    _enable_auth(client)
    csrf = client.cookies.get("pony_csrf")

    r = client.post("/api/admin/users", json={"username": "carol", "role": "user"},
                     headers={"x-csrf-token": csrf})
    carol_pw = r.json()["temporary_password"]

    r = client.post("/api/auth/tokens", json={"username": "carol", "password": carol_pw})
    carol_token = r.json()["token"]

    r = client.get("/api/generations", headers={"authorization": f"Bearer {carol_token}"})
    assert r.status_code == 200

    users = client.get("/api/admin/users").json()
    carol_id = next(u["id"] for u in users if u["username"] == "carol")

    r = client.patch(f"/api/admin/users/{carol_id}/disabled", json={"disabled": True},
                      headers={"x-csrf-token": csrf})
    assert r.status_code == 200

    r = client.get("/api/generations", headers={"authorization": f"Bearer {carol_token}"})
    assert r.status_code == 401


def test_assisted_prompt_safe_switch_reaches_worker_and_profile(client, monkeypatch):
    from backend.services import prompt_worker

    monkeypatch.setenv("PONY_ENABLE_PROMPT_WORKER", "1")
    _enable_auth(client)
    calls = []

    async def propose(worker, renderer, payload):
        calls.append(payload)
        return {"female": 1, "male": 0, "subjects": ["woman"], "details": [], "action": [], "setting": ["bar"],
                "time_weather": ["night"], "framing": ["upper body"], "lighting": ["neon lights"], "medium": "",
                "style": "realistic", "aspect": "portrait", "avoid": [], "alt_lighting": ["candlelight"],
                "alt_framing": ["close up"], "notes": ""}

    monkeypatch.setattr(prompt_worker, "propose", propose)
    headers = {"x-csrf-token": client.cookies.get("pony_csrf")}
    url = "/api/assisted/prompts"
    free = client.post(url, json={"description": "A woman in a bar", "model": "pony", "safe": False}, headers=headers)
    assert free.status_code == 200, free.text
    assert calls[-1]["safe"] is False and "rating_safe" not in free.json()["positive_prompt"]
    default = client.post(url, json={"description": "A woman in a bar", "model": "pony"}, headers=headers).json()
    assert calls[-1]["safe"] is True and default["positive_prompt"].endswith("rating_safe")
    assert client.post(url, json={"description": "x", "safe": "maybe"}, headers=headers).status_code == 422


def test_assisted_status_follows_the_call_and_requires_login(client, monkeypatch):
    import asyncio

    from backend.services import prompt_worker

    _enable_auth(client)
    assert client.get("/api/assisted/status").json() == {"phase": "idle", "operation": None, "elapsed_seconds": None}
    mine = prompt_worker._begin_activity("propose")
    try:
        assert client.get("/api/assisted/status").json()["phase"] == "waiting"
        assert prompt_worker._begin_activity("evaluate") is None  # a second call does not take over the slot
        mine["phase"] = "freeing"
        body = client.get("/api/assisted/status").json()
        assert body["phase"] == "freeing" and body["operation"] == "propose" and body["elapsed_seconds"] >= 0

        async def stage(self, url, **kwargs):
            class Reply:
                def json(self_inner):
                    return {"stage": "loading"}
            return Reply()

        mine["phase"] = "working"
        monkeypatch.setattr("httpx.AsyncClient.get", stage)
        assert client.get("/api/assisted/status").json()["phase"] == "loading"
    finally:
        prompt_worker._end_activity(mine)
    assert prompt_worker.activity is None
    client.cookies.clear()
    assert client.get("/api/assisted/status").status_code in (401, 403)
