"""Persona routes (per user): saved fictional adult characters."""

from uuid import UUID

from fastapi import APIRouter, Depends, Response

from backend.auth import current_user, require_csrf
from backend.models import PersonaIn
from backend.services import personas

router = APIRouter(prefix="/api")


@router.get("/personas")
async def my_personas(response: Response, user: dict = Depends(current_user)):
    response.headers["Cache-Control"] = "no-store"
    return personas.list_personas(user["id"])


@router.post("/personas", dependencies=[Depends(require_csrf)])
async def create_persona(body: PersonaIn, user: dict = Depends(current_user)):
    return personas.create_persona(user["id"], body)


@router.put("/personas/{persona_id}", dependencies=[Depends(require_csrf)])
async def update_persona(persona_id: UUID, body: PersonaIn, user: dict = Depends(current_user)):
    return personas.update_persona(persona_id, user["id"], body)


@router.delete("/personas/{persona_id}", dependencies=[Depends(require_csrf)])
async def delete_persona(persona_id: UUID, user: dict = Depends(current_user)):
    personas.delete_persona(persona_id, user["id"])
    return {"ok": True}
