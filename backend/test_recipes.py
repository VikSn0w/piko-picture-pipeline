"""Recipes: per-user named settings."""

from backend.conftest import enable_auth
from backend.test_evaluator import csrf
from backend.test_references import other_user

GOOD = {"model": "lustify10", "width": 1024, "height": 1536, "steps": 8, "cfg": 1.0, "sampler": "euler",
        "scheduler": "simple", "negative": "", "prompt": "A candid photo", "seed": 42, "batch": 4,
        "character": "00000000-0000-0000-0000-000000000000"}


def save(client, name="Portrait", settings=None):
    return client.post("/api/recipes", json={"name": name, "settings": settings or GOOD}, headers=csrf(client))


def test_save_list_and_never_store_seed_or_references(client):
    enable_auth(client)
    r = save(client)
    assert r.status_code == 200, r.text
    (item,) = client.get("/api/recipes").json()
    s = item["settings"]
    assert item["name"] == "Portrait" and s["model"] == "lustify10" and (s["width"], s["height"]) == (1024, 1536)
    assert s["prompt"] == "A candid photo"
    assert not {"seed", "character", "edit", "face", "batch"} & set(s)


def test_a_recipe_without_a_prompt_has_none(client):
    enable_auth(client)
    save(client, "No prompt", {k: v for k, v in GOOD.items() if k != "prompt"})
    (item,) = client.get("/api/recipes").json()
    assert "prompt" not in item["settings"]


def test_same_name_updates_and_names_are_trimmed(client):
    enable_auth(client)
    save(client, "Look")
    r = save(client, "  look  ", {**GOOD, "steps": 12})
    assert r.json()["updated"] is True
    (item,) = client.get("/api/recipes").json()
    assert item["settings"]["steps"] == 12


def test_invalid_settings_and_names_are_refused(client):
    enable_auth(client)
    assert save(client, "bad", {**GOOD, "model": "nope"}).status_code == 422
    assert save(client, "bad", {**GOOD, "steps": 0}).status_code == 422
    assert save(client, "   ").status_code == 422
    assert client.post("/api/recipes", json={"name": "x", "settings": {}, "extra": 1}, headers=csrf(client)).status_code == 422


def test_recipes_are_private_and_limited(client):
    enable_auth(client)
    first = save(client, "Mine").json()
    other_user(client)
    assert client.get("/api/recipes").json() == []
    assert client.delete(f"/api/recipes/{first['id']}", headers=csrf(client)).status_code == 404
    for i in range(50):
        assert save(client, f"r{i}").status_code == 200
    assert save(client, "one too many").status_code == 429


def test_delete_a_recipe(client):
    enable_auth(client)
    rid = save(client).json()["id"]
    assert client.delete(f"/api/recipes/{rid}", headers=csrf(client)).status_code == 200
    assert client.get("/api/recipes").json() == []
