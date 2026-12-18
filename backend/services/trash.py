"""Trash: deleted images wait for config.TRASH_DAYS before they are removed for good.

Deleting moves the file from config.OUTPUT to config.TRASH and records `deleted_at`; the Gallery can list the
caller's trash, restore an image (the file goes back, the row is undeleted) or delete it forever. A daily task
(services/maintenance.py) removes what is older than the retention. Only the owner sees an image in the trash.
"""

import json
import time

from fastapi import HTTPException

from backend import config
from backend.database import connect

DAY = 86400


def _name(image: str) -> str:
    name = image.rsplit("/", 1)[-1]
    if not name or name.startswith(".") or "\\" in name:
        raise HTTPException(404, "Image not found")
    return name


def _owned(db, job_id: str, image: str, user_id: str):
    row = db.execute(
        "SELECT g.job_id, g.image, g.deleted_at, j.settings FROM image_gallery g "
        "JOIN generations j ON j.id = g.job_id "
        "WHERE g.job_id=? AND g.image=? AND g.deleted=1 AND j.user_id=?", (job_id, image, user_id)).fetchone()
    if not row:
        raise HTTPException(404, "Image not found in the trash")
    return row


def trash_path(image: str):
    path = (config.TRASH / _name(image)).resolve()
    if path.parent != config.TRASH.resolve():
        raise HTTPException(404, "Image not found")
    return path


def list_trash(user_id: str) -> list[dict]:
    now = time.time()
    with connect() as db:
        rows = db.execute(
            "SELECT g.job_id, g.image, g.deleted_at, j.settings FROM image_gallery g "
            "JOIN generations j ON j.id = g.job_id WHERE g.deleted=1 AND j.user_id=? "
            "ORDER BY g.deleted_at DESC, g.updated DESC", (user_id,)).fetchall()
    items = []
    for row in rows:
        if not trash_path(row["image"]).is_file():  # purged, or deleted before the trash existed
            continue
        settings = json.loads(row["settings"])
        deleted_at = row["deleted_at"] or now
        items.append({
            "job_id": row["job_id"], "image": row["image"], "deleted_at": deleted_at,
            "days_left": max(0, round((deleted_at + config.TRASH_DAYS * DAY - now) / DAY, 1)),
            "prompt": settings.get("prompt", ""), "model": settings.get("model"),
            "width": settings.get("width"), "height": settings.get("height"),
        })
    return items


def restore(user_id: str, job_id: str, image: str) -> None:
    with connect() as db:
        row = _owned(db, job_id, image, user_id)
        source = trash_path(row["image"])
        target = config.OUTPUT / source.name
        if not source.is_file():
            raise HTTPException(404, "The file is no longer in the trash")
        if target.exists():
            raise HTTPException(409, "A file with this name already exists")
        source.replace(target)
        db.execute("UPDATE image_gallery SET deleted=0, deleted_at=NULL, updated=? WHERE job_id=? AND image=?",
                   (time.time(), job_id, image))


def delete_forever(user_id: str, job_id: str, image: str) -> None:
    with connect() as db:
        row = _owned(db, job_id, image, user_id)
    trash_path(row["image"]).unlink(missing_ok=True)
    _drop_poster(row["image"])


def _drop_poster(image: str) -> None:
    """A video's first-frame still is kept in outputs/ while the video is in the trash; it goes with the video for good."""
    if image.lower().endswith(".mp4"):
        from backend.services.video import poster_path
        poster_path(config.OUTPUT / image.rsplit("/", 1)[-1]).unlink(missing_ok=True)


def purge_expired(now: float | None = None) -> int:
    """Removes trashed files older than the retention (by `deleted_at`, else the file's mtime); returns how many."""
    now = time.time() if now is None else now
    limit = now - config.TRASH_DAYS * DAY
    with connect() as db:
        stamps = {row["image"].rsplit("/", 1)[-1]: row["deleted_at"] for row in
                  db.execute("SELECT image, deleted_at FROM image_gallery WHERE deleted=1").fetchall()}
    removed = 0
    for path in config.TRASH.iterdir():
        if not path.is_file():
            continue
        stamp = stamps.get(path.name) or path.stat().st_mtime
        if stamp < limit:
            path.unlink(missing_ok=True)
            _drop_poster(path.name)
            removed += 1
    return removed
