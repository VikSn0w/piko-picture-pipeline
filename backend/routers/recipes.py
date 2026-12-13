"""Recipe routes (per user)."""

from uuid import UUID

from fastapi import APIRouter, Depends, Response

from backend.auth import current_user, require_csrf
from backend.models import RecipeIn
from backend.services import recipes

router = APIRouter(prefix="/api")


@router.get("/recipes")
async def my_recipes(response: Response, user: dict = Depends(current_user)):
    response.headers["Cache-Control"] = "no-store"
    return recipes.list_recipes(user["id"])


@router.post("/recipes", dependencies=[Depends(require_csrf)])
async def save_recipe(body: RecipeIn, user: dict = Depends(current_user)):
    return recipes.save_recipe(user["id"], body.name, body.settings)


@router.delete("/recipes/{recipe_id}", dependencies=[Depends(require_csrf)])
async def remove_recipe(recipe_id: UUID, user: dict = Depends(current_user)):
    recipes.delete_recipe(user["id"], str(recipe_id))
    return {"ok": True}
