"""Trash and health routes."""

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import FileResponse

from backend import config
from backend.auth import current_user, require_csrf
from backend.database import connect
from backend.models import GalleryRef
from backend.services import maintenance, trash

router = APIRouter(prefix="/api")


@router.get("/health")
async def health():
    """Public and minimal (for monitoring): is the app up, is the GPU machine reachable, is the backup fresh."""
    return maintenance.health()


@router.get("/gallery/trash")
async def my_trash(response: Response, user: dict = Depends(current_user)):
    """The caller's deleted images that can still be restored, newest first."""
    response.headers["Cache-Control"] = "no-store"
    return {"retention_days": config.TRASH_DAYS, "items": trash.list_trash(user["id"])}


@router.get("/gallery/trash/image")
async def trash_image(job_id: str, image: str, user: dict = Depends(current_user)):
    with connect() as db:
        trash._owned(db, job_id, image, user["id"])
    path = trash.trash_path(image)
    if not path.is_file():
        raise HTTPException(404, "The file is no longer in the trash")
    return FileResponse(path, headers={"Cache-Control": "private, no-store"})


@router.post("/gallery/trash/restore", dependencies=[Depends(require_csrf)])
async def restore(body: GalleryRef, user: dict = Depends(current_user)):
    trash.restore(user["id"], str(body.job_id), body.image)
    return {"ok": True}


@router.post("/gallery/trash/delete", dependencies=[Depends(require_csrf)])
async def delete_forever(body: GalleryRef, user: dict = Depends(current_user)):
    trash.delete_forever(user["id"], str(body.job_id), body.image)
    return {"ok": True}
