"""Image Evaluator persistence and image preparation.

Automatic reports live in `image_evaluations`, never in `image_gallery`:
the user's five-star rating and the model's scores stay separate.
"""

import base64
import io
import json
import re
import time
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException
from PIL import Image

from backend.database import connect

MODEL_NAME = "Qwen3-VL-4B-Instruct"
MAX_SIDE = 1024


def prepare_image(path: Path) -> str:
    """Downscaled JPEG (longest side 1024) as base64: upscales can be 30 MB PNGs."""
    with Image.open(path) as image:
        image = image.convert("RGB")
        image.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
        buffer = io.BytesIO()
        image.save(buffer, "JPEG", quality=90)
    return base64.b64encode(buffer.getvalue()).decode()


def _row(row) -> dict:
    report = json.loads(row["report"])
    return {"id": row["id"], "job_id": row["job_id"], "image": row["image"], "model": row["model"],
            "created": row["created"], **report}


def save(job_id: str, image: str, user_id: str, report: dict) -> dict:
    evaluation_id = str(uuid4())
    with connect() as db:
        db.execute(
            "INSERT INTO image_evaluations (id, job_id, image, user_id, model, created, overall, confidence, report)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (evaluation_id, job_id, image, user_id, MODEL_NAME, time.time(),
             report["overall"], report["confidence"], json.dumps(report)),
        )
        row = db.execute("SELECT * FROM image_evaluations WHERE id=?", (evaluation_id,)).fetchone()
    return _row(row)


def for_job(job_id: str, user_id: str) -> list[dict]:
    with connect() as db:
        owner = db.execute("SELECT 1 FROM generations WHERE id=? AND user_id=?", (job_id, user_id)).fetchone()
        if owner is None:
            raise HTTPException(404, "Generation not found")
        rows = db.execute(
            "SELECT * FROM image_evaluations WHERE job_id=? AND user_id=? ORDER BY created DESC",
            (job_id, user_id),
        ).fetchall()
    return [_row(r) for r in rows]


# --- Calibration -------------------------------------------------------------------------
# Qwen3-VL-4B describes defects correctly in its observations and then still scores the
# image 9/10 (seen: two girls under "1girl, solo", floating boots, artifacts 10/10). The
# scores are therefore made consistent with the model's own observations, in code.

_COUNT = re.compile(r"^(\d+)(\+)?(girl|boy)s?$")


def expected_people(prompt: str) -> int | None:
    """Exact number of people the prompt's Danbooru count tags ask for; None if unknown."""
    tags = [t.strip().lower() for t in prompt.split(",")]
    if "no humans" in tags:
        return 0
    total, found = 0, False
    for tag in tags:
        match = _COUNT.match(tag)
        if match:
            if match.group(2):  # "6+girls": a lower bound, not an exact count
                return None
            total, found = total + int(match.group(1)), True
    if found:
        return total
    return 1 if "solo" in tags else None


def _sentence(text: str) -> str:
    text = text.strip()
    text = text[:1].upper() + text[1:]
    return (text if text.endswith((".", "!", "?")) else text + ".")[:300]


def calibrate(report: dict, prompt: str) -> dict:
    """Public report (no observations) whose scores agree with the observations."""
    observed = report["observations"]
    scores = dict(report["scores"])
    issues: list[dict] = []

    expected = expected_people(prompt)
    if expected is not None and observed["people"] != expected:
        scores["prompt_adherence"] = min(scores["prompt_adherence"], 4)
        wanted = "no people" if expected == 0 else f"{expected} person" if expected == 1 else f"{expected} people"
        issues.append({"category": "prompt_adherence", "severity": "high",
                       "description": f"Prompt asks for {wanted}, the image shows {observed['people']}."})

    anomalies = observed["anomalies"]
    if anomalies:
        scores["artifacts"] = min(scores["artifacts"], {1: 7, 2: 5}.get(len(anomalies), 4))
        scores["coherence"] = min(scores["coherence"], max(4, 9 - len(anomalies)))
        issues += [{"category": "artifacts", "severity": "medium", "description": _sentence(a)} for a in anomalies]

    mismatches = observed["mismatches"]
    if mismatches:
        scores["prompt_adherence"] = min(scores["prompt_adherence"], max(3, 9 - 2 * len(mismatches)))
        issues += [{"category": "prompt_adherence", "severity": "medium", "description": _sentence(m)}
                   for m in mismatches]

    seen = {i["description"].lower() for i in issues}
    issues += [i for i in report["issues"] if i["description"].lower() not in seen]
    values = list(scores.values())
    overall = min(report["overall"], round(sum(values) / len(values)), min(values) + 2)
    return {"scores": scores, "overall": overall, "confidence": min(report["confidence"], 0.9),
            "summary": report["summary"], "issues": issues[:8]}
