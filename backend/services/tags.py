"""Automatic tags for the Gallery.

Tags are derived, never typed by the user: from the job's own settings (model, format, type, hires, LoRA)
and from keywords in its prompt (subject, style, explicit content). The rules are plain keyword matching,
not image recognition, so they describe what was *asked*, not what came out. They are computed by the
pure `derive_tags` (also used for jobs coming from the live feed) and mirrored into `job_tags` so that the
history can be filtered and counted in SQL. `job_tags` is derived data: it can be dropped and is rebuilt
lazily by `sync` (bump TAG_VERSION to force a rebuild after changing the rules).
"""
import re
import sqlite3

from backend.database import connect

TAG_VERSION = 2
ACTIVE_STATES = ("waiting", "dispatching", "queued", "running")
TAG_RE = re.compile(r"^[a-z0-9][a-z0-9:_-]{0,39}$")

# Whole words only (so "sexy" or "cockpit" do not match). Matched on the positive prompt after dropping
# "no <word>" / "without <word>", so "no nudity, no nsfw" does not tag a picture as explicit.
_NSFW = (
    "nsfw", "explicit", "nude", "naked", "topless", "nipple", "nipples", "pussy", "vulva", "vagina", "anus",
    "asshole", "ass", "genital", "genitals", "penis", "cock", "dick", "cum", "cumshot", "blowjob", "sex",
    "intercourse", "buttocks", "tits", "rating_explicit", "rating_questionable",
)
_SUBJECTS: dict[str, tuple[str, ...]] = {
    "person": ("woman", "women", "man", "men", "girl", "boy", "person", "people", "lady", "guy", "couple",
               "female", "male", "musician", "musicians", "1girl", "1boy", "2girls", "model"),
    "selfie": ("selfie", "selfies"),
    "portrait": ("portrait", "headshot", "closeup", "close-up"),
    "scenery": ("landscape", "mountain", "mountains", "forest", "beach", "ocean", "sea", "lake", "valley",
                "sunset", "sunrise", "river", "desert", "meadow"),
    "city": ("city", "street", "skyline", "urban", "building", "buildings", "alley"),
    "animal": ("cat", "dog", "horse", "bird", "animal", "wolf", "fox", "dragon", "lion", "tiger"),
    "night": ("night", "moonlight", "midnight", "neon", "nighttime"),
}
_STYLES: dict[str, tuple[str, ...]] = {
    "photo": ("photo", "photograph", "photography", "photorealistic", "iphone", "dslr", "35mm", "candid"),
    "illustration": ("anime", "manga", "illustration", "cartoon", "cel", "comic"),
    "painting": ("painting", "watercolor", "acrylic", "canvas", "gouache"),
}
_NEGATED = re.compile(r"\b(?:no|without)\s+[\w-]+")
_WORDS = re.compile(r"[a-z0-9_][a-z0-9_-]*")


def _words(prompt: str) -> set[str]:
    return set(_WORDS.findall(_NEGATED.sub(" ", prompt.lower())))


def derive_tags(kind: str | None, parent_job_id: str | None, settings: dict) -> list[str]:
    tags: set[str] = set()
    model = settings.get("model")
    if isinstance(model, str) and TAG_RE.match(model):
        tags.add(f"model:{model}")

    # Jobs made from a picture: a revision derives from another job (parent_job_id, set by the Image
    # Corrector); an img2img without a parent comes from "Use as base" / an uploaded start image.
    if settings.get("edit"):
        tags.add("type:edit")
    elif kind == "video":
        tags.add("type:video")
    elif kind == "upscale":
        tags.add("type:upscale")
    elif parent_job_id:
        tags.add("type:revision")
    elif kind in ("img2img", "inpaint"):
        tags.add("type:base-image")
    else:
        tags.add("type:text")

    width, height = settings.get("width"), settings.get("height")
    if isinstance(width, int) and isinstance(height, int) and width > 0 and height > 0:
        tags.add("format:square" if width == height else "format:portrait" if height > width else "format:landscape")
    if settings.get("hires"):
        tags.add("feature:hires")
    if settings.get("loras"):
        tags.add("feature:lora")
    if settings.get("character"):
        tags.add("feature:character")

    words = _words(str(settings.get("prompt") or ""))
    for name, keywords in _SUBJECTS.items():
        if words.intersection(keywords):
            tags.add(f"subject:{name}")
    for name, keywords in _STYLES.items():
        if words.intersection(keywords):
            tags.add(f"style:{name}")
    if words.intersection(_NSFW):
        tags.add("content:nsfw")
    return sorted(tags)


def sync(db: sqlite3.Connection, user_id: str) -> int:
    """Index the user's finished jobs that have no tags yet (or old ones). Returns how many were indexed."""
    marks = ",".join("?" * len(ACTIVE_STATES))
    rows = db.execute(f"""
        SELECT g.id, g.kind, g.parent_job_id, g.settings
        FROM generations g LEFT JOIN job_tag_index i ON i.job_id = g.id
        WHERE g.user_id=? AND g.state NOT IN ({marks}) AND (i.version IS NULL OR i.version < ?)
    """, (user_id, *ACTIVE_STATES, TAG_VERSION)).fetchall()
    import json
    for row in rows:
        try:
            settings = json.loads(row["settings"])
        except ValueError:
            settings = {}
        db.execute("DELETE FROM job_tags WHERE job_id=?", (row["id"],))
        db.executemany("INSERT INTO job_tags (job_id, tag) VALUES (?, ?)",
                       [(row["id"], t) for t in derive_tags(row["kind"], row["parent_job_id"], settings)])
        db.execute("INSERT OR REPLACE INTO job_tag_index (job_id, version) VALUES (?, ?)", (row["id"], TAG_VERSION))
    return len(rows)


def parse_tag_list(raw: str | None) -> list[str]:
    """Comma separated tags from a query string; anything that is not a well-formed tag is an error."""
    if not raw:
        return []
    tags = [part.strip() for part in raw.split(",") if part.strip()]
    if len(tags) > 12 or not all(TAG_RE.match(t) for t in tags):
        raise ValueError("Invalid tag list")
    return tags


def collections(user_id: str) -> list[dict]:
    """Every tag in use with how many images and jobs carry it (the automatic collections)."""
    marks = ",".join("?" * len(ACTIVE_STATES))
    with connect() as db:
        sync(db, user_id)
        rows = db.execute(f"""
            SELECT t.tag, COUNT(*) AS jobs, COALESCE(SUM(json_array_length(g.images)), 0) AS images
            FROM job_tags t JOIN generations g ON g.id = t.job_id
            WHERE g.user_id=? AND g.state NOT IN ({marks})
            GROUP BY t.tag ORDER BY t.tag
        """, (user_id, *ACTIVE_STATES)).fetchall()
    return [{"tag": r["tag"], "jobs": r["jobs"], "images": r["images"]} for r in rows if r["images"] > 0]
