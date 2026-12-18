"""Personas: saved fictional characters (identity, body and outfit blocks) and their expansion into prompts.

A prompt written for a scene says only pose, light and place; `{identity}`, `{body}` and `{outfit}` are replaced by the persona's blocks
when the job is queued. The job stores the expanded prompt (so changing the persona later never changes old renders) plus
`persona` and `scene` (the prompt as written, with the placeholders) so settings can be reused.
"""

import json
import re
import time
from uuid import uuid4

from fastapi import HTTPException

from backend.database import connect
from backend.models import PersonaIn

MAX_PER_USER = 30
PLACEHOLDERS = ("{identity}", "{body}", "{outfit}")
MAX_PROMPT = 4000


def _serialize(row) -> dict:
    return {
        "id": row["id"], "name": row["name"], "kind": row["kind"], "age": row["age"], "identity": row["identity"],
        "body": row["body"], "outfit": row["outfit"], "avoid": row["avoid"], "reference_id": row["reference_id"],
        "seeds": json.loads(row["seeds"]),
        "status": "fictional, adult, virtual" if row["kind"] == "person" else "fictional, non-human, virtual",
        "updated": row["updated"],
    }


def _check_reference(reference_id, user_id: str) -> str | None:
    if reference_id is None:
        return None
    from backend.services.references import get_reference
    get_reference(reference_id, user_id)  # 404 unless it is the caller's own
    return str(reference_id)


def list_personas(user_id: str) -> list[dict]:
    with connect() as db:
        rows = db.execute("SELECT * FROM personas WHERE user_id=? ORDER BY name COLLATE NOCASE", (user_id,)).fetchall()
    return [_serialize(r) for r in rows]


def get_persona(persona_id, user_id: str) -> dict:
    with connect() as db:
        row = db.execute("SELECT * FROM personas WHERE id=? AND user_id=?", (str(persona_id), user_id)).fetchone()
    if not row:
        raise HTTPException(404, "Persona not found")
    return _serialize(row)


def create_persona(user_id: str, body: PersonaIn) -> dict:
    name = " ".join(body.name.split())
    reference = _check_reference(body.reference_id, user_id)
    with connect() as db:
        if db.execute("SELECT 1 FROM personas WHERE user_id=? AND name=? COLLATE NOCASE", (user_id, name)).fetchone():
            raise HTTPException(409, "A persona with this name already exists")
        if db.execute("SELECT COUNT(*) FROM personas WHERE user_id=?", (user_id,)).fetchone()[0] >= MAX_PER_USER:
            raise HTTPException(429, f"At most {MAX_PER_USER} personas; delete one first")
        persona_id, now = str(uuid4()), time.time()
        db.execute("""INSERT INTO personas (id, user_id, name, kind, age, identity, body, outfit, avoid, reference_id, seeds, created, updated)
                      VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                   (persona_id, user_id, name, body.kind, body.age, body.identity.strip(), body.body.strip(),
                    body.outfit.strip(), body.avoid.strip(), reference, json.dumps(body.seeds), now, now))
    return get_persona(persona_id, user_id)


def update_persona(persona_id, user_id: str, body: PersonaIn) -> dict:
    get_persona(persona_id, user_id)
    name = " ".join(body.name.split())
    reference = _check_reference(body.reference_id, user_id)
    with connect() as db:
        if db.execute("SELECT 1 FROM personas WHERE user_id=? AND name=? COLLATE NOCASE AND id<>?",
                      (user_id, name, str(persona_id))).fetchone():
            raise HTTPException(409, "A persona with this name already exists")
        db.execute("""UPDATE personas SET name=?, kind=?, age=?, identity=?, body=?, outfit=?, avoid=?, reference_id=?, seeds=?, updated=?
                      WHERE id=? AND user_id=?""",
                   (name, body.kind, body.age, body.identity.strip(), body.body.strip(), body.outfit.strip(), body.avoid.strip(),
                    reference, json.dumps(body.seeds), time.time(), str(persona_id), user_id))
    return get_persona(persona_id, user_id)


def delete_persona(persona_id, user_id: str) -> None:
    with connect() as db:
        if not db.execute("DELETE FROM personas WHERE id=? AND user_id=?", (str(persona_id), user_id)).rowcount:
            raise HTTPException(404, "Persona not found")


def uses_placeholders(prompt: str) -> bool:
    return any(p in prompt for p in PLACEHOLDERS)


def expand(prompt: str, persona: dict) -> str:
    """The prompt with `{identity}` and `{body}` replaced. An empty block leaves no stray punctuation behind."""
    text = (prompt.replace("{identity}", persona["identity"]).replace("{body}", persona["body"])
            .replace("{outfit}", persona["outfit"]))
    text = " ".join(text.split()).replace(" ,", ",").replace(" .", ".")
    text = re.sub(r",(\s*,)+", ",", text)  # an empty block leaves ", ,"
    return re.sub(r"^[,\s]+|,\s*(?=\.|$)", "", text)


def apply_to_job(settings, user_id: str) -> dict | None:
    """Expands the placeholders of a validated `Generation` in place. Returns the extra stored fields, or None without persona.

    Rules: a persona needs at least one placeholder in the prompt and the other way round; the result must still fit the prompt limit.
    """
    has = uses_placeholders(settings.prompt)
    if settings.persona is None:
        if has:
            raise HTTPException(422, "The prompt uses {identity}, {body} or {outfit}: choose a persona")
        return None
    if not has:
        raise HTTPException(422, "A persona is set but the prompt has no {identity}, {body} or {outfit} to replace")
    persona = get_persona(settings.persona, user_id)
    expanded = expand(settings.prompt, persona)
    if not expanded or len(expanded) > MAX_PROMPT:
        raise HTTPException(422, f"The prompt with the persona is {len(expanded)} characters (max {MAX_PROMPT})")
    scene = settings.prompt
    settings.prompt = expanded
    return {"scene": scene}
