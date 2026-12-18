"""Authenticated image serving: replaces the old unauthenticated
StaticFiles mount on /images (see CHANGELOG 2026-12-09)."""

from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse, Response
from PIL import Image

from backend import config
from backend.auth import auth_enabled, current_user
from backend.database import connect
from backend.services.gallery import get_source, owner_of_image
from backend.services.thumbnails import UnsupportedSource, thumbnail

images_router = APIRouter()


@images_router.get("/images/{filename}")
async def serve_image(filename: str, user: dict = Depends(current_user)):
    if filename != Path(filename).name:
        raise HTTPException(400, "Invalid image path")

    path = (config.OUTPUT / filename).resolve()

    if path.parent != config.OUTPUT.resolve() or not path.is_file():
        raise HTTPException(404, "Image not found")

    owner = owner_of_image(filename)

    # Images are private to the generation's owner, admins included:
    # admins manage accounts, not other people's galleries.
    if not owner or owner["user_id"] != user["id"]:
        raise HTTPException(404, "Image not found")

    return FileResponse(path)


def _thumbnail_source(job_id: UUID, image: str, user_id: str) -> Path:
    _, path = get_source(job_id, image, user_id, still=False)
    if path.suffix.lower() == '.mp4':
        from backend.services.video import poster_path
        path = poster_path(path)
        if not path.is_file():
            raise HTTPException(404, 'Thumbnail unavailable')
    with connect() as db:
        deleted = db.execute(
            'SELECT 1 FROM image_gallery WHERE job_id=? AND image=? AND deleted=1', (str(job_id), image),
        ).fetchone()
    if deleted:
        raise HTTPException(404, 'Image not found')
    return path


@images_router.get(
    '/api/generations/{job_id}/thumbnail',
    response_class=Response,
    responses={200: {'description': 'WebP thumbnail', 'content': {'image/webp': {
        'schema': {'type': 'string', 'format': 'binary'},
    }}}, 401: {'description': 'Authentication required'},
        404: {'description': 'Thumbnail unavailable or image not found'},
        422: {'description': 'Invalid parameters or unsupported source'}},
)
def serve_thumbnail(job_id: UUID, image: str = Query(min_length=1, max_length=300),
                    user: dict = Depends(current_user)):
    if not auth_enabled():
        raise HTTPException(404, 'Thumbnail unavailable')
    path = _thumbnail_source(job_id, image, user['id'])
    try:
        data = thumbnail(user['id'], path)
    except FileNotFoundError:
        raise HTTPException(404, 'Image not found') from None
    except (OSError, UnsupportedSource, Image.DecompressionBombError):
        raise HTTPException(422, 'Unsupported thumbnail source') from None
    # An image may have been deleted while a cache miss was being rendered.
    _thumbnail_source(job_id, image, user['id'])
    return Response(data, media_type='image/webp', headers={'Cache-Control': 'private, no-store'})
