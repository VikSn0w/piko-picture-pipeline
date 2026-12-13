"""Routes for private reference images (start-from-reference img2img)."""

from uuid import UUID

from fastapi import APIRouter, Depends, Response
from fastapi.responses import FileResponse

from backend.auth import current_user, require_csrf
from backend.models import ReferenceGeneration, ReferenceUpload
from backend.services import loras
from backend.services.references import (
    create_reference, create_reference_job, delete_reference, get_reference, list_references,
)

router = APIRouter(prefix="/api")


@router.post("/references", dependencies=[Depends(require_csrf)])
async def upload_reference(body: ReferenceUpload, user: dict = Depends(current_user)):
    return create_reference(body, user["id"])


@router.get("/references")
async def my_references(response: Response, user: dict = Depends(current_user)):
    response.headers["Cache-Control"] = "no-store"
    return list_references(user["id"])


@router.get("/references/{reference_id}/image")
async def reference_image(reference_id: UUID, user: dict = Depends(current_user)):
    _row, path = get_reference(reference_id, user["id"])
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "private, no-store"})


@router.delete("/references/{reference_id}", dependencies=[Depends(require_csrf)])
async def remove_reference(reference_id: UUID, user: dict = Depends(current_user)):
    delete_reference(reference_id, user["id"])
    return {"ok": True}


@router.post("/generate/from-reference", dependencies=[Depends(require_csrf)])
async def generate_from_reference(body: ReferenceGeneration, user: dict = Depends(current_user)):
    await loras.validate([body])
    return create_reference_job(body, user["id"])
