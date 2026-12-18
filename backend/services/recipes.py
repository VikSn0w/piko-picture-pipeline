"""Recipes: named, reusable generation settings (model, size, steps, sampler, LoRAs, hires, optional prompt)."""

import json
import time
from uuid import uuid4

from fastapi import HTTPException
from pydantic import ValidationError

from backend.database import connect
from backend.models import Generation

MAX_PER_USER = 50
NEVER_STORED = {"seed", "character", "edit", "face", "batch", "persona"}


def clean(settings: dict) -> dict:
    """Validated and normalised through the Generation model (so a recipe can always be applied); no seed or references."""
    raw = {key: value for key, value in settings.items() if key not in NEVER_STORED}
    had_prompt = bool(str(raw.get("prompt") or "").strip())
    try:
        parsed = Generation.model_validate({**raw, "prompt": raw.get("prompt") if had_prompt else "x"})
    except ValidationError as exc:
        raise HTTPException(422, "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()[:3])) from None
    data = parsed.model_dump(mode="json", exclude=NEVER_STORED)
    if not had_prompt:
        data.pop("prompt")
    return data


def list_recipes(user_id: str) -> list[dict]:
    with connect() as db:
        rows = db.execute("SELECT id, name, settings, created FROM recipes WHERE user_id=? ORDER BY name COLLATE NOCASE",
                          (user_id,)).fetchall()
    return [{"id": r["id"], "name": r["name"], "created": r["created"], "settings": json.loads(r["settings"])} for r in rows]


def save_recipe(user_id: str, name: str, settings: dict) -> dict:
    name = " ".join(name.split())
    if not name:
        raise HTTPException(422, "A recipe needs a name")
    data = clean(settings)
    with connect() as db:
        row = db.execute("SELECT id FROM recipes WHERE user_id=? AND name=? COLLATE NOCASE", (user_id, name)).fetchone()
        if row:  # same name: the recipe is updated, as when you save a file again
            db.execute("UPDATE recipes SET settings=?, created=? WHERE id=?", (json.dumps(data), time.time(), row["id"]))
            return {"id": row["id"], "name": name, "settings": data, "updated": True}
        count = db.execute("SELECT COUNT(*) FROM recipes WHERE user_id=?", (user_id,)).fetchone()[0]
        if count >= MAX_PER_USER:
            raise HTTPException(429, f"At most {MAX_PER_USER} recipes; delete one first")
        recipe_id = str(uuid4())
        db.execute("INSERT INTO recipes (id, user_id, name, settings, created) VALUES (?,?,?,?,?)",
                   (recipe_id, user_id, name, json.dumps(data), time.time()))
    return {"id": recipe_id, "name": name, "settings": data, "updated": False}


def delete_recipe(user_id: str, recipe_id: str) -> None:
    with connect() as db:
        if not db.execute("DELETE FROM recipes WHERE id=? AND user_id=?", (recipe_id, user_id)).rowcount:
            raise HTTPException(404, "Recipe not found")
