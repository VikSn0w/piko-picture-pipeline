"""Persona drafts: the language model writes the blocks of a persona from an idea; nothing is saved."""

from backend.conftest import enable_auth
from backend.services import prompt_worker
from backend.test_evaluator import csrf

URL = "/api/assisted/persona-drafts"
SHEET = {"name": "Kitty", "age": None, "identity": "Kitty, a cream kitten", "body": "tiny", "outfit": "silver armour", "avoid": "no helmet"}


def worker(monkeypatch, sheet, calls=None):
    async def persona_draft(worker, renderer, payload):
        if calls is not None:
            calls.append(payload)
        return sheet

    monkeypatch.setenv("PONY_ENABLE_PROMPT_WORKER", "1")
    monkeypatch.setattr(prompt_worker, "persona_draft", persona_draft)


def test_a_draft_comes_back_and_is_not_saved(client, monkeypatch):
    calls = []
    worker(monkeypatch, SHEET, calls)
    enable_auth(client)
    r = client.post(URL, json={"idea": " un gattino cavaliere ", "kind": "character"}, headers=csrf(client))
    assert r.status_code == 200, r.text
    assert r.json() == SHEET and calls == [{"idea": "un gattino cavaliere", "kind": "character"}]
    assert client.get("/api/personas").json() == []  # a draft is only a starting point


def test_the_age_must_match_the_kind(client, monkeypatch):
    enable_auth(client)
    worker(monkeypatch, SHEET)
    assert client.post(URL, json={"idea": "a woman", "kind": "person"}, headers=csrf(client)).status_code == 502
    worker(monkeypatch, {**SHEET, "age": 44})
    assert client.post(URL, json={"idea": "a cat", "kind": "character"}, headers=csrf(client)).status_code == 502
    assert client.post(URL, json={"idea": "a woman", "kind": "person"}, headers=csrf(client)).status_code == 200
    worker(monkeypatch, {**SHEET, "age": 17})
    assert client.post(URL, json={"idea": "a woman", "kind": "person"}, headers=csrf(client)).status_code == 502


def test_an_idea_about_a_minor_never_reaches_the_model(client, monkeypatch):
    calls = []
    worker(monkeypatch, {**SHEET, "age": 30}, calls)
    enable_auth(client)
    for idea in ("a teenager in a school uniform", "una bambina con le trecce", "a 12 year old child", "UNDERAGE girl", "una ragazzina"):
        r = client.post(URL, json={"idea": idea, "kind": "person"}, headers=csrf(client))
        assert r.status_code == 422, idea
    assert calls == []
    assert client.post(URL, json={"idea": "a woman in her forties", "kind": "person"}, headers=csrf(client)).status_code == 200


def test_the_route_needs_login_csrf_the_feature_and_valid_input(client, monkeypatch):
    enable_auth(client)
    monkeypatch.delenv("PONY_ENABLE_PROMPT_WORKER", raising=False)
    assert client.post(URL, json={"idea": "x", "kind": "character"}, headers=csrf(client)).status_code == 404  # feature off
    worker(monkeypatch, SHEET)
    assert client.post(URL, json={"idea": "x", "kind": "character"}).status_code == 403  # no CSRF
    assert client.post(URL, json={"idea": "", "kind": "character"}, headers=csrf(client)).status_code == 422
    assert client.post(URL, json={"idea": "x", "kind": "robot"}, headers=csrf(client)).status_code == 422
    assert client.post(URL, json={"idea": "x" * 601, "kind": "character"}, headers=csrf(client)).status_code == 422
