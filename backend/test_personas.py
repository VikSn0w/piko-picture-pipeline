"""Personas: saved fictional adult characters, `{identity}`/`{body}` expansion and the `persona` field of a job."""

import json

from backend.conftest import enable_auth
from backend.database import connect
from backend.test_evaluator import csrf
from backend.test_references import other_user

CARD = {"name": "Marta", "age": 42, "identity": "a woman with a soft rounded face, hazel eyes and auburn hair",
        "body": "a tall athletic build", "avoid": "no tattoos on the forearms", "seeds": [4242, 7777]}


def create(client, **over):
    return client.post("/api/personas", json={**CARD, **over}, headers=csrf(client))


def generate(client, prompt, persona=None, **over):
    body = {"model": "lustify10", "prompt": prompt, "steps": 8, "cfg": 1.0, "sampler": "euler", "scheduler": "simple", **over}
    if persona:
        body["persona"] = persona
    return client.post("/api/generate", json=body, headers=csrf(client))


def stored(job_id):
    with connect() as db:
        return json.loads(db.execute("SELECT settings FROM generations WHERE id=?", (job_id,)).fetchone()["settings"])


def test_create_list_update_delete(client):
    enable_auth(client)
    card = create(client).json()
    assert card["name"] == "Marta" and card["status"] == "fictional, adult, virtual" and card["seeds"] == [4242, 7777]
    assert [c["id"] for c in client.get("/api/personas").json()] == [card["id"]]
    r = client.put(f"/api/personas/{card['id']}", json={**CARD, "body": "a slim build"}, headers=csrf(client))
    assert r.status_code == 200 and r.json()["body"] == "a slim build"
    assert client.delete(f"/api/personas/{card['id']}", headers=csrf(client)).status_code == 200
    assert client.get("/api/personas").json() == []


def test_the_persona_must_be_an_adult_and_names_are_unique(client):
    enable_auth(client)
    assert create(client, age=17).status_code == 422
    assert create(client, age=0).status_code == 422
    assert create(client, seeds=[-1]).status_code == 422
    assert create(client).status_code == 200
    assert create(client, name="marta").status_code == 409


def test_placeholders_are_expanded_and_the_job_keeps_the_scene(client):
    enable_auth(client)
    card = create(client).json()
    job = generate(client, "A candid photo of {identity}, {body}, reading by a window at dusk", persona=card["id"]).json()
    s = stored(job["id"])
    assert s["prompt"] == ("A candid photo of a woman with a soft rounded face, hazel eyes and auburn hair, "
                           "a tall athletic build, reading by a window at dusk")
    assert s["scene"].startswith("A candid photo of {identity}") and s["persona"] == card["id"]
    # editing the card later never changes the render already queued
    client.put(f"/api/personas/{card['id']}", json={**CARD, "identity": "someone else"}, headers=csrf(client))
    assert "auburn hair" in stored(job["id"])["prompt"]


def test_placeholder_and_persona_must_go_together(client):
    enable_auth(client)
    card = create(client).json()
    assert generate(client, "A photo of {identity}").status_code == 422            # placeholder without persona
    assert generate(client, "A photo of a lighthouse", persona=card["id"]).status_code == 422  # persona without placeholder
    assert generate(client, "A photo of a lighthouse").status_code == 200           # plain jobs are unchanged


def test_the_expanded_prompt_must_fit_and_empty_blocks_leave_no_punctuation(client):
    enable_auth(client)
    long = create(client, name="Long", identity="x" * 3000, body="y" * 3000).json()
    assert generate(client, "{identity} {body}", persona=long["id"]).status_code == 422
    short = create(client, name="Plain", identity="a woman with red hair", body="").json()
    job = generate(client, "A photo of {identity}, {body}, in a garden", persona=short["id"]).json()
    assert stored(job["id"])["prompt"] == "A photo of a woman with red hair, in a garden"


def test_personas_are_private_and_batches_use_them(client):
    enable_auth(client)
    card = create(client).json()
    r = client.post("/api/generate/batch", headers=csrf(client), json={"jobs": [
        {"model": "lustify10", "prompt": "{identity} on a beach", "persona": card["id"], "steps": 8, "cfg": 1, "sampler": "euler", "scheduler": "simple"},
        {"model": "lustify10", "prompt": "{identity} in a kitchen", "persona": card["id"], "steps": 8, "cfg": 1, "sampler": "euler", "scheduler": "simple"}]})
    assert r.status_code == 200 and r.json()["count"] == 2
    other_user(client)
    assert client.get("/api/personas").json() == []
    assert generate(client, "{identity}", persona=card["id"]).status_code == 404
    assert client.put(f"/api/personas/{card['id']}", json=CARD, headers=csrf(client)).status_code == 404
    assert client.delete(f"/api/personas/{card['id']}", headers=csrf(client)).status_code == 404


def test_unknown_fields_are_refused_so_clients_must_send_only_the_card(client):
    enable_auth(client)
    card = create(client).json()
    assert client.put(f"/api/personas/{card['id']}", json={**CARD, "id": card["id"]}, headers=csrf(client)).status_code == 422


KITTEN = {"name": "The Kitten Knight", "kind": "character", "identity": "a fluffy cream kitten with big eyes and a pink bow",
          "body": "a tiny kitten body, upright on its hind legs", "outfit": "fitted silver plate armour and a short cream cape",
          "avoid": "no helmet"}


def test_a_non_human_character_has_no_age_and_an_outfit(client):
    enable_auth(client)
    r = client.post("/api/personas", json=KITTEN, headers=csrf(client))
    assert r.status_code == 200
    card = r.json()
    assert card["kind"] == "character" and card["age"] is None and card["status"] == "fictional, non-human, virtual"
    assert card["outfit"].startswith("fitted silver")
    # an age sent with a character is ignored, never stored
    r = client.put(f"/api/personas/{card['id']}", json={**KITTEN, "age": 30}, headers=csrf(client))
    assert r.status_code == 200 and r.json()["age"] is None


def test_a_person_still_needs_an_age_of_18_or_more(client):
    enable_auth(client)
    assert create(client, age=None).status_code == 422
    assert create(client, age=17).status_code == 422
    assert create(client, kind="person", age=18).status_code == 200
    assert create(client, name="Unknown kind", kind="alien").status_code == 422


def test_outfit_is_a_placeholder_like_identity_and_body(client):
    enable_auth(client)
    card = client.post("/api/personas", json=KITTEN, headers=csrf(client)).json()
    job = generate(client, "{identity}, wearing {outfit}, standing on a misty moor", persona=card["id"]).json()
    prompt = stored(job["id"])["prompt"]
    assert prompt == "a fluffy cream kitten with big eyes and a pink bow, wearing fitted silver plate armour and a short cream cape, standing on a misty moor"
    assert generate(client, "{outfit} on a moor").status_code == 422  # a placeholder without a persona
    assert generate(client, "a plain prompt", persona=card["id"]).status_code == 422


def test_the_table_of_the_first_version_is_migrated_without_losing_rows(client):
    from backend.database import init_schema
    enable_auth(client)
    card = create(client).json()
    with connect() as db:
        user_id = db.execute("SELECT user_id FROM personas WHERE id=?", (card["id"],)).fetchone()[0]
        db.execute("DROP TABLE personas")
        db.execute("""CREATE TABLE personas (id TEXT PRIMARY KEY, user_id TEXT NOT NULL, name TEXT NOT NULL,
            age INTEGER NOT NULL CHECK (age >= 18), identity TEXT NOT NULL DEFAULT '', body TEXT NOT NULL DEFAULT '',
            avoid TEXT NOT NULL DEFAULT '', reference_id TEXT, seeds TEXT NOT NULL DEFAULT '[]', created REAL NOT NULL,
            updated REAL NOT NULL, UNIQUE(user_id, name))""")
        db.execute("INSERT INTO personas VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                   ("old-1", user_id, "Elena", 27, "id text", "body text", "avoid text", None, "[1, 2]", 1.0, 2.0))
    init_schema()
    init_schema()  # a second run changes nothing
    row = client.get("/api/personas").json()
    assert [(p["name"], p["kind"], p["age"], p["identity"], p["outfit"], p["seeds"]) for p in row] == [("Elena", "person", 27, "id text", "", [1, 2])]
    assert client.post("/api/personas", json=KITTEN, headers=csrf(client)).status_code == 200
