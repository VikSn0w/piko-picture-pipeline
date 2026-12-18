"""SQLite connection helper + schema migrations for Pony Studio.

All migrations are additive and idempotent (CREATE TABLE IF NOT EXISTS /
ALTER TABLE ... ADD COLUMN guarded by a PRAGMA table_info check), so running
init_schema() against an already-migrated database is a no-op.
"""

import sqlite3
from contextlib import contextmanager

from backend import config


@contextmanager
def connect():
    # sqlite3.Connection's own context manager only commits/rolls back
    # the transaction on exit, it never closes the connection (and the fd
    # it holds on studio.sqlite3). Wrap it so every `with connect() as db`
    # call site keeps working unchanged but the fd is actually released.
    # (This caused a real fd-exhaustion outage before it was wrapped —
    # see CHANGELOG 2026-12-09.)
    db = sqlite3.connect(config.DB)
    db.row_factory = sqlite3.Row
    try:
        with db:
            yield db
    finally:
        db.close()


def _columns(db, table):
    return {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}


def init_schema():
    with connect() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS reference_images (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                created REAL NOT NULL,
                width INTEGER NOT NULL,
                height INTEGER NOT NULL
            )
        """)
        db.execute("CREATE INDEX IF NOT EXISTS reference_images_user ON reference_images (user_id, created)")
        db.execute("""
            CREATE TABLE IF NOT EXISTS image_evaluations (
                id TEXT PRIMARY KEY,
                job_id TEXT NOT NULL,
                image TEXT NOT NULL,
                user_id TEXT,
                model TEXT NOT NULL,
                created REAL NOT NULL,
                overall INTEGER NOT NULL CHECK (overall BETWEEN 1 AND 10),
                confidence REAL NOT NULL CHECK (confidence BETWEEN 0 AND 1),
                report TEXT NOT NULL
            )
        """)
        db.execute("CREATE INDEX IF NOT EXISTS image_evaluations_job ON image_evaluations (job_id, image, created)")
        db.execute("""
            CREATE TABLE IF NOT EXISTS prompt_worker_lease (
                slot INTEGER PRIMARY KEY CHECK (slot = 1),
                lease_id TEXT NOT NULL,
                worker_url TEXT NOT NULL
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS generations (
                id TEXT PRIMARY KEY,
                created REAL NOT NULL,
                settings TEXT NOT NULL,
                state TEXT NOT NULL,
                images TEXT NOT NULL DEFAULT '[]',
                error TEXT
            )
        """)

    with connect() as db:
        columns = _columns(db, "generations")

        if "remote_id" not in columns:
            db.execute("ALTER TABLE generations ADD COLUMN remote_id TEXT")
            db.execute("UPDATE generations SET remote_id=id")

        # A restart mid-submission leaves an ambiguous state: we don't know
        # if ComfyUI actually received the prompt, so never auto-retry it.
        db.execute("""
            UPDATE generations
            SET state='uncertain',
                error='Interrupted during submission; verify ComfyUI history'
            WHERE state='dispatching'
        """)

    with connect() as db:
        columns = _columns(db, "generations")

        for name, definition in [
            ("kind", "TEXT NOT NULL DEFAULT 'generation'"),
            ("source_image", "TEXT"),
            ("scale", "INTEGER")
        ]:
            if name not in columns:
                db.execute(f"ALTER TABLE generations ADD COLUMN {name} {definition}")

        # Legacy like/dislike table. The API that wrote to it was removed
        # (superseded by image_gallery.rating), but existing rows are kept
        # for history/migration below — see CHANGELOG 2026-12-09.
        db.execute("""
            CREATE TABLE IF NOT EXISTS image_feedback (
                job_id TEXT NOT NULL,
                image TEXT NOT NULL,
                vote INTEGER NOT NULL CHECK(vote IN (-1, 0, 1)),
                note TEXT NOT NULL DEFAULT '',
                updated REAL NOT NULL,
                PRIMARY KEY(job_id, image)
            )
        """)

    with connect() as db:
        columns = _columns(db, "generations")

        if "batch_id" not in columns:
            db.execute("ALTER TABLE generations ADD COLUMN batch_id TEXT")

    with connect() as db:
        columns = _columns(db, "generations")

        for name in ("started_at", "finished_at"):
            if name not in columns:
                db.execute(f"ALTER TABLE generations ADD COLUMN {name} REAL")

        gallery_exists = db.execute("""
            SELECT name FROM sqlite_master
            WHERE type='table' AND name='image_gallery'
        """).fetchone()

        db.execute("""
            CREATE TABLE IF NOT EXISTS image_gallery (
                job_id TEXT NOT NULL,
                image TEXT NOT NULL,
                rating INTEGER NOT NULL DEFAULT 0
                    CHECK(rating BETWEEN 0 AND 5),
                note TEXT NOT NULL DEFAULT '',
                hidden INTEGER NOT NULL DEFAULT 0,
                deleted INTEGER NOT NULL DEFAULT 0,
                updated REAL NOT NULL,
                PRIMARY KEY(job_id, image)
            )
        """)

        # Derived data (see services/tags.py): safe to drop, rebuilt lazily. Rollback:
        #   DROP TABLE job_tags; DROP TABLE job_tag_index;
        db.execute("""
            CREATE TABLE IF NOT EXISTS job_tags (
                job_id TEXT NOT NULL,
                tag TEXT NOT NULL,
                PRIMARY KEY(job_id, tag)
            ) WITHOUT ROWID
        """)
        db.execute("CREATE INDEX IF NOT EXISTS idx_job_tags_tag ON job_tags(tag, job_id)")
        db.execute("""
            CREATE TABLE IF NOT EXISTS job_tag_index (
                job_id TEXT PRIMARY KEY,
                version INTEGER NOT NULL
            )
        """)

        if not gallery_exists:
            db.execute("""
                INSERT OR IGNORE INTO image_gallery
                    (job_id, image, rating, note, updated)
                SELECT job_id, image,
                    CASE vote
                        WHEN 1 THEN 5
                        WHEN -1 THEN 1
                        ELSE 0
                    END,
                    note, updated
                FROM image_feedback
            """)

    with connect() as db:
        columns = _columns(db, "generations")

        if "user_id" not in columns:
            db.execute("ALTER TABLE generations ADD COLUMN user_id TEXT")

        # Auto-fix runs: one row per image that asked for the automatic face pass. Rollback: DROP TABLE autofix_runs.
        db.execute("""
            CREATE TABLE IF NOT EXISTS autofix_runs (
                job_id TEXT NOT NULL,
                image TEXT NOT NULL,
                state TEXT NOT NULL,
                attempts INTEGER NOT NULL DEFAULT 0,
                note TEXT NOT NULL DEFAULT '',
                child_id TEXT,
                updated REAL NOT NULL,
                PRIMARY KEY(job_id, image)
            )
        """)

        # Recipes: named sets of generation settings per user. Rollback: DROP TABLE recipes.
        db.execute("""
            CREATE TABLE IF NOT EXISTS recipes (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                name TEXT NOT NULL,
                settings TEXT NOT NULL,
                created REAL NOT NULL,
                UNIQUE(user_id, name)
            )
        """)

        # Personas: saved characters (identity, body and outfit text blocks) per user. `kind` 'person' is a fictional adult
        # (age 18 or more, enforced here too); 'character' is a non-human one (animal, mascot, creature) and has no age.
        # Rollback of the 2026-12-18 change: restore the database backup (a plain DROP COLUMN would lose the characters).
        def personas_table(name: str) -> str:
            return f"""
                CREATE TABLE IF NOT EXISTS {name} (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    age INTEGER,
                    kind TEXT NOT NULL DEFAULT 'person' CHECK (kind IN ('person', 'character')),
                    identity TEXT NOT NULL DEFAULT '',
                    body TEXT NOT NULL DEFAULT '',
                    outfit TEXT NOT NULL DEFAULT '',
                    avoid TEXT NOT NULL DEFAULT '',
                    reference_id TEXT,
                    seeds TEXT NOT NULL DEFAULT '[]',
                    created REAL NOT NULL,
                    updated REAL NOT NULL,
                    UNIQUE(user_id, name),
                    CHECK (kind = 'character' OR (age IS NOT NULL AND age >= 18))
                )
            """
        if not _columns(db, "personas"):
            db.execute(personas_table("personas"))
        elif "kind" not in _columns(db, "personas"):  # table of the first version: age was NOT NULL, no kind/outfit
            db.execute(personas_table("personas_new"))
            db.execute("""
                INSERT INTO personas_new (id, user_id, name, age, kind, identity, body, outfit, avoid, reference_id, seeds, created, updated)
                SELECT id, user_id, name, age, 'person', identity, body, '', avoid, reference_id, seeds, created, updated FROM personas
            """)
            db.execute("DROP TABLE personas")
            db.execute("ALTER TABLE personas_new RENAME TO personas")

        # Trash: when an image was deleted (the file waits in config.TRASH). Rollback: harmless to leave.
        if "deleted_at" not in _columns(db, "image_gallery"):
            db.execute("ALTER TABLE image_gallery ADD COLUMN deleted_at REAL")

        # Image Corrector revisions (kind 'img2img' / 'inpaint'): the job they
        # derive from and the private mask file under config.MASKS.
        for name in ("parent_job_id", "mask_image"):
            if name not in columns:
                db.execute(f"ALTER TABLE generations ADD COLUMN {name} TEXT")
        db.execute("CREATE INDEX IF NOT EXISTS generations_parent ON generations (parent_job_id)")
