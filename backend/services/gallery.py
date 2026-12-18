"""Job persistence, gallery metadata and batch progress estimation.

Everything here is scoped per-user (every read/write takes or filters by
user_id) except historical timing samples in batch_progress(), which stay
global on purpose: they describe checkpoint/sampler speed on the shared
GPU, not private content (see ARCHITECTURE.md).
"""

import json
import secrets
import time
from pathlib import Path
from statistics import median
from uuid import uuid4

from fastapi import HTTPException

from backend import config, state
from backend.database import connect
from backend.services.tags import derive_tags, sync

# Total pixels per job (width x height x batch). Measured on the RTX 4090 with
# ComfyUI: 2048x1024x4 peaks at ~22.3 GiB of 24 GiB, so this is the ceiling.
MAX_JOB_PIXELS = 4 * 2048 * 1024


def update_job(job_id, state_, images=None, error=None):
    now = time.time()

    terminal = state_ in ("completed", "failed", "cancelled", "uncertain")

    with connect() as db:
        db.execute("""
            UPDATE generations
            SET state=?, images=?, error=?,
                started_at=CASE
                    WHEN ?='dispatching'
                    THEN COALESCE(started_at, ?)
                    ELSE started_at
                END,
                finished_at=CASE
                    WHEN ?
                    THEN COALESCE(finished_at, ?)
                    ELSE finished_at
                END
            WHERE id=?
        """, (
            state_, json.dumps(images or []), error,
            state_, now, terminal, now, job_id
        ))

    if state_ in ("completed", "failed", "cancelled"):
        from backend.services.uploads import release  # stand-alone upscale inputs only live while the job does
        release(job_id)


def serialize(row):
    item = dict(row)
    item.pop("mask_image", None)  # private input file name, not part of the API
    item["tags"] = derive_tags(item.get("kind"), item.get("parent_job_id"), json.loads(item["settings"]))
    item["settings"] = json.loads(item["settings"])
    item["images"] = json.loads(item["images"])

    with connect() as db:
        metadata = db.execute("""
            SELECT image, rating, note, hidden, deleted
            FROM image_gallery
            WHERE job_id=?
        """, (item["id"],)).fetchall()

    item["gallery_meta"] = {
        row["image"]: {
            "rating": row["rating"],
            "note": row["note"],
            "hidden": bool(row["hidden"]),
            "deleted": bool(row["deleted"])
        }
        for row in metadata
    }

    item["images"] = [
        image for image in item["images"]
        if not item["gallery_meta"].get(image, {}).get("deleted")
    ]

    item["progress"] = state.progress_data.get(
        item.get("remote_id")
    ) if item["state"] in ("queued", "running") else None

    started = item.get("started_at")
    finished = item.get("finished_at")

    item["elapsed_seconds"] = (
        round(max(0, (finished or time.time()) - started), 1)
        if started is not None else None
    )

    item["duration_seconds"] = (
        round(max(0, finished - started), 2)
        if started is not None and finished is not None
        and item["state"] == "completed"
        else None
    )

    return item


def snapshot(user_id):
    """Live feed for the WebSocket: active jobs plus a small window of the
    most recent terminal ones (for instant "just finished" feedback in the
    Create/Queue pages), deliberately NOT the full history — see
    history() below for that, used by the paginated Gallery page."""
    with connect() as db:
        rows = db.execute("""
            SELECT * FROM generations
            WHERE user_id=?
            AND (
                state IN ('waiting','dispatching','queued','running')
                OR id IN (
                    SELECT id FROM generations
                    WHERE user_id=?
                    ORDER BY created DESC LIMIT 20
                )
            )
            ORDER BY created DESC
        """, (user_id, user_id)).fetchall()

    return [serialize(row) for row in rows]


def _like(term):
    return "%" + term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


SORTS = {
    "newest": "created DESC",
    "oldest": "created ASC",
    "rating": ("(SELECT MAX(COALESCE(g.rating,0)) FROM json_each(generations.images) je "
               "LEFT JOIN image_gallery g ON g.job_id=generations.id AND g.image=je.value "
               "WHERE COALESCE(g.deleted,0)=0) DESC, created DESC"),
    # Fastest first; jobs without timing go last.
    "duration": "(finished_at IS NULL OR started_at IS NULL), (finished_at - started_at) ASC, created DESC",
}
VISIBILITY = {"visible": "COALESCE(g.hidden,0)=0", "hidden": "COALESCE(g.hidden,0)=1"}


def history(user_id, limit=50, offset=0, q=None, tags=(), exclude=(),
            visibility="all", rating=None, sort="newest"):
    """Paginated, terminal-only job history for the Gallery page. Active
    jobs are excluded on purpose: they live in the WebSocket feed and can
    still be changing state while this page is being read.

    Filters apply to whole jobs: `tags` must all be present, none of `exclude` may be, and every word of
    `q` must appear in the prompt, in a tag or in a note. `visibility` ("visible", "hidden", "all"), `rating`
    (0-5, None = any) and `sort` ("newest", "oldest", "rating", "duration") work on images: a job is kept
    when at least one of its images that is not deleted matches (rating sort uses its best image)."""
    if visibility not in (*VISIBILITY, "all") or sort not in SORTS or (rating is not None and not 0 <= rating <= 5):
        raise ValueError("Invalid gallery filter")
    limit = max(1, min(limit, 200))
    offset = max(0, offset)

    where = ["user_id=?", "state NOT IN ('waiting','dispatching','queued','running')"]
    args = [user_id]
    for tag in tags:
        where.append("EXISTS (SELECT 1 FROM job_tags t WHERE t.job_id=generations.id AND t.tag=?)")
        args.append(tag)
    for tag in exclude:
        where.append("NOT EXISTS (SELECT 1 FROM job_tags t WHERE t.job_id=generations.id AND t.tag=?)")
        args.append(tag)
    for term in (q or "").lower().split()[:8]:
        like = _like(term[:80])
        where.append("""(lower(json_extract(settings,'$.prompt')) LIKE ? ESCAPE '\\'
            OR EXISTS (SELECT 1 FROM job_tags t WHERE t.job_id=generations.id AND t.tag LIKE ? ESCAPE '\\')
            OR EXISTS (SELECT 1 FROM image_gallery n WHERE n.job_id=generations.id AND lower(n.note) LIKE ? ESCAPE '\\'))""")
        args += [like, like, like]
    image_conditions = ["COALESCE(g.deleted,0)=0"]
    if visibility in VISIBILITY:
        image_conditions.append(VISIBILITY[visibility])
    if rating is not None:
        image_conditions.append("COALESCE(g.rating,0)=?")
    if visibility != "all" or rating is not None:
        where.append("EXISTS (SELECT 1 FROM json_each(generations.images) je "
                     "LEFT JOIN image_gallery g ON g.job_id=generations.id AND g.image=je.value "
                     f"WHERE {' AND '.join(image_conditions)})")
        if rating is not None:
            args.append(rating)
    clause = " AND ".join(where)

    with connect() as db:
        sync(db, user_id)
        total = db.execute(f"SELECT COUNT(*) FROM generations WHERE {clause}", args).fetchone()[0]
        rows = db.execute(
            f"SELECT * FROM generations WHERE {clause} ORDER BY {SORTS[sort]} LIMIT ? OFFSET ?",
            (*args, limit, offset)).fetchall()

    return {
        "items": [serialize(row) for row in rows],
        "total": total,
        "limit": limit,
        "offset": offset
    }


def enqueue(items, user_id):
    result = []
    records = []
    batch_id = str(uuid4()) if len(items) > 1 else None

    for settings in items:
        pixels = settings.output_pixels
        if pixels > MAX_JOB_PIXELS:
            raise HTTPException(
                422,
                f"Image batch too large: {pixels / 1e6:.1f} MP requested, "
                f"max {MAX_JOB_PIXELS / 1e6:.1f} MP (width x height x batch"
                f"{', hires pass included' if settings.hires else ''})",
            )

        if not settings.prompt.strip():
            raise HTTPException(422, "Empty prompt")

        if settings.character is not None:
            from backend.services.references import get_reference
            if settings.model != "klein":
                raise HTTPException(422, "A character reference works with Klein only")
            get_reference(settings.character, user_id)  # 404 unless it is the caller's own
            if settings.face is not None:
                get_reference(settings.face, user_id)

        if settings.seed is None:
            settings.seed = secrets.randbelow(2147483648)

        from backend.services.personas import apply_to_job
        extra = apply_to_job(settings, user_id)  # expands {identity}/{body}; 422/404 for a bad persona
        stored = settings.model_dump_json()
        if extra:
            stored = json.dumps({**json.loads(stored), **extra})

        job_id = str(uuid4())

        records.append((
            job_id, time.time(),
            stored, "waiting", batch_id, user_id
        ))

        result.append({"id": job_id, "seed": settings.seed})

    with connect() as db:
        db.executemany("""
            INSERT INTO generations
            (id, created, settings, state, batch_id, user_id)
            VALUES (?, ?, ?, ?, ?, ?)
        """, records)

    return result


def get_source(job_id, image, user_id, *, still=True):
    with connect() as db:
        row = db.execute(
            "SELECT * FROM generations WHERE id=? AND state='completed' AND user_id=?",
            (str(job_id), user_id)
        ).fetchone()

    if not row or image not in json.loads(row["images"]):
        raise HTTPException(404, "Image not found")

    filename = image.removeprefix("/images/")

    if filename != Path(filename).name:
        raise HTTPException(400, "Invalid image path")

    path = (config.OUTPUT / filename).resolve()

    if path.parent != config.OUTPUT.resolve() or not path.is_file():
        raise HTTPException(404, "Image file missing")

    if still and path.suffix.lower() == ".mp4":
        raise HTTPException(422, "Not available for videos")

    return row, path


def owner_of_image(filename: str):
    """Resolve the generations row that produced `filename`, for ACL checks
    on direct /images/<file> requests (filenames are `{job_id}_{i}.png`)."""
    job_id = filename.rsplit("_", 1)[0]

    with connect() as db:
        return db.execute(
            "SELECT user_id FROM generations WHERE id=?", (job_id,)
        ).fetchone()


def create_upscale_job(row, path, scale, user_id, refine=None):
    """`refine`: None, or (model, strength) for the tile pass of Upscale + detail."""
    from PIL import Image

    with Image.open(path) as image:
        width, height = image.size

    # Limit the native 4x intermediate image to 32 MP.
    if width * height * 16 > 33554432:
        raise HTTPException(422, "Source image too large for this upscaler")

    settings = json.loads(row["settings"])
    settings.update({
        "width": width * scale,
        "height": height * scale,
        "batch": 1
    })
    if refine is not None:
        from backend.services.tiles import refine_settings
        settings["refine"] = refine_settings(width * scale, height * scale, refine[0], settings, refine[1])

    new_id = str(uuid4())

    with connect() as db:
        db.execute("""
            INSERT INTO generations
            (id, created, settings, state, kind, source_image, scale, user_id)
            VALUES (?, ?, ?, 'waiting', 'upscale', ?, ?, ?)
        """, (
            new_id, time.time(),
            json.dumps(settings),
            path.name, scale, user_id
        ))

    return new_id


def apply_gallery_update(job_id, image, rating, note, hidden, delete, path):
    job_id = str(job_id)

    with connect() as db:
        if delete:
            dependent = db.execute("""
                SELECT id FROM generations
                WHERE kind IN ('upscale','img2img','inpaint','video')
                AND source_image=?
                AND state IN ('waiting','dispatching','queued','running')
                LIMIT 1
            """, (path.name,)).fetchone()

            if dependent:
                raise HTTPException(409, "Image required by an active upscale or revision job")

        db.execute("""
            INSERT OR IGNORE INTO image_gallery
                (job_id, image, updated)
            VALUES (?, ?, ?)
        """, (job_id, image, time.time()))

        db.execute("""
            UPDATE image_gallery
            SET rating=COALESCE(?, rating),
                note=COALESCE(?, note),
                hidden=COALESCE(?, hidden),
                deleted=CASE WHEN ? THEN 1 ELSE deleted END,
                deleted_at=CASE WHEN ? THEN ? ELSE deleted_at END,
                updated=?
            WHERE job_id=? AND image=?
        """, (rating, note, hidden, delete, delete, time.time(), time.time(), job_id, image))

        if delete:
            # Not removed yet: the file waits in the trash (see services/trash.py) and can be restored.
            try:
                config.TRASH.mkdir(exist_ok=True)
                path.replace(config.TRASH / path.name)
            except OSError as exc:
                raise HTTPException(500, "Could not delete image") from exc


def timing_signature(row):
    settings = json.loads(row["settings"])

    return (
        row["kind"],
        settings.get("model"),
        settings.get("width"),
        settings.get("height"),
        settings.get("steps"),
        settings.get("batch"),
        settings.get("sampler"),
        settings.get("scheduler"),
        row["scale"],
        settings.get("denoise")
    )


def batch_progress(user_id):
    with connect() as db:
        batch = db.execute("""
            SELECT batch_id FROM generations
            WHERE batch_id IS NOT NULL AND user_id=?
            ORDER BY
                CASE WHEN state IN (
                    'waiting','dispatching','queued','running'
                ) THEN 0 ELSE 1 END,
                CASE WHEN state IN (
                    'waiting','dispatching','queued','running'
                ) THEN created END ASC,
                created DESC
            LIMIT 1
        """, (user_id,)).fetchone()

        if not batch:
            return None

        rows = db.execute("""
            SELECT * FROM generations
            WHERE batch_id=? AND user_id=?
        """, (batch["batch_id"], user_id)).fetchall()

        historical = db.execute("""
            SELECT * FROM generations
            WHERE state='completed'
            AND started_at IS NOT NULL
            AND finished_at IS NOT NULL
            ORDER BY finished_at DESC LIMIT 300
        """).fetchall()

    samples = {}

    for row in historical:
        duration = row["finished_at"] - row["started_at"]

        if duration > 0:
            samples.setdefault(timing_signature(row), []).append(duration)

    completed = sum(row["state"] == "completed" for row in rows)
    failed = sum(row["state"] in ("failed", "uncertain", "cancelled") for row in rows)
    active = [row for row in rows if row["state"] in state.ACTIVE]
    if not active:
        return None  # API_CONTRACT: reported only while a batch has jobs left; a finished one must not linger

    remaining = 0.0
    known = True

    for row in active:
        durations = samples.get(timing_signature(row))

        if not durations:
            known = False
            break

        estimated = median(durations)

        if row["started_at"] is not None:
            estimated -= time.time() - row["started_at"]

        remaining += max(1, estimated)

    return {
        "id": batch["batch_id"],
        "total": len(rows),
        "completed": completed,
        "failed": failed,
        "finished": completed + failed,
        "remaining_seconds": (
            round(remaining, 1)
            if known and state.gpu_state.get("online")
            else None
        )
    }
