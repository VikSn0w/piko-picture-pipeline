"""Auto-fix: the optional automatic face pass. One pass per image, never a loop."""

import asyncio
import base64
import io
import json
import time

import pytest
from PIL import Image

from backend.conftest import enable_auth
from backend.database import connect
from backend.services import autofix
from backend.services.gpu_manager import GPUBusyError
from backend.test_evaluator import completed_job, csrf
from backend.test_revisions import job_row


def face_mask(size=(2048, 1536)) -> str:
    mask = Image.new("L", size, 0)
    mask.paste(255, (800, 200, 1100, 560))
    buffer = io.BytesIO()
    mask.save(buffer, "PNG")
    return base64.b64encode(buffer.getvalue()).decode()


def flag(job_id, **extra):
    with connect() as db:
        settings = json.loads(db.execute("SELECT settings FROM generations WHERE id=?", (job_id,)).fetchone()["settings"])
        settings.update({"autofix": True, **extra})
        db.execute("UPDATE generations SET settings=? WHERE id=?", (json.dumps(settings), job_id))


def run(coro):
    return asyncio.run(coro)


def runs():
    with connect() as db:
        return [dict(row) for row in db.execute("SELECT * FROM autofix_runs ORDER BY job_id")]


def children(job_id):
    with connect() as db:
        return db.execute("SELECT * FROM generations WHERE parent_job_id=?", (job_id,)).fetchall()


@pytest.fixture
def masked(monkeypatch):
    async def found(path):
        return face_mask()
    monkeypatch.setattr(autofix, "find_face", found)


def test_a_flagged_job_gets_exactly_one_detail_pass(client, masked):
    enable_auth(client)
    job_id, _ = completed_job("admin")
    flag(job_id)
    first = run(autofix.tick())
    assert first == {"discovered": 1, "handled": 1}
    (child,) = children(job_id)
    settings = json.loads(child["settings"])
    assert child["kind"] == "inpaint" and child["state"] == "waiting"
    assert settings["auto"] is True and settings["autofix"] is False and settings["detail_boxes"]
    assert settings["model"] == "wai" and settings["prompt"] == "a lighthouse in a storm"  # a generation keeps its own
    again = run(autofix.tick())  # nothing new: no second pass, and the child is not itself flagged
    assert again == {"discovered": 0, "handled": 0} and len(children(job_id)) == 1
    assert [r["state"] for r in runs()] == ["done"]


def test_an_unflagged_job_is_left_alone(client, masked):
    enable_auth(client)
    job_id, _ = completed_job("admin")
    assert run(autofix.tick()) == {"discovered": 0, "handled": 0}
    assert not children(job_id)


def test_old_jobs_are_not_picked_up(client, masked):
    enable_auth(client)
    job_id, _ = completed_job("admin")
    flag(job_id)
    with connect() as db:
        db.execute("UPDATE generations SET created=? WHERE id=?", (time.time() - 3 * 86400, job_id))
    assert (run(autofix.tick()))["discovered"] == 0


def test_no_face_means_nothing_is_made(client, monkeypatch):
    enable_auth(client)
    async def nothing(path):
        return None
    monkeypatch.setattr(autofix, "find_face", nothing)
    job_id, _ = completed_job("admin")
    flag(job_id)
    run(autofix.tick())
    assert not children(job_id)
    assert [(r["state"], r["note"]) for r in runs()] == [("skipped", "no face found")]


def test_a_busy_gpu_is_retried_then_given_up_quietly(client, monkeypatch):
    enable_auth(client)
    async def busy(path):
        raise GPUBusyError("ComfyUI has queued work")
    monkeypatch.setattr(autofix, "find_face", busy)
    job_id, _ = completed_job("admin")
    flag(job_id)
    run(autofix.tick())
    assert [r["state"] for r in runs()] == ["pending"] and not children(job_id)
    attempts = autofix.GIVE_UP_AFTER // autofix.RETRY_SECONDS
    for _ in range(attempts):
        run(autofix.tick())
    (entry,) = runs()
    assert entry["state"] == "gave_up" and entry["note"] == "GPU busy" and not children(job_id)
    assert (run(autofix.tick()))["handled"] == 0  # finished means finished


def test_an_edit_is_repainted_with_a_multi_step_model_and_loses_its_references(client, masked):
    enable_auth(client)
    job_id, _ = completed_job("admin")
    flag(job_id, edit=True, character="00000000-0000-0000-0000-000000000000", face="11111111-1111-1111-1111-111111111111",
         model="klein", prompt="Put her in a red sweater")
    run(autofix.tick())
    (child,) = children(job_id)
    s = json.loads(child["settings"])
    assert s["model"] == "lustify" and s["edit"] is False and s["character"] is None and s["face"] is None
    assert "red sweater" not in s["prompt"] and s["steps"] > 8


def test_the_revision_slots_being_full_defers_instead_of_failing(client, masked):
    enable_auth(client)
    ids = [completed_job("admin")[0] for _ in range(5)]  # the per-user limit is 4 active revisions
    for job_id in ids:
        flag(job_id)
    run(autofix.tick())
    states = sorted(r["state"] for r in runs())
    assert states.count("done") == 4 and states.count("pending") == 1 and "skipped" not in states  # MAX_ACTIVE_PER_USER


def test_the_switch_is_off_without_the_masker(monkeypatch):
    monkeypatch.delenv("PONY_ENABLE_IMAGE_MASKER", raising=False)
    assert autofix.enabled() is False
    monkeypatch.setenv("PONY_ENABLE_IMAGE_MASKER", "1")
    assert autofix.enabled() is True
    monkeypatch.setenv("PONY_DISABLE_AUTOFIX", "1")
    assert autofix.enabled() is False


def test_generate_accepts_the_flag_and_capabilities_report_it(client, monkeypatch):
    enable_auth(client)
    monkeypatch.delenv("PONY_ENABLE_IMAGE_MASKER", raising=False)
    assert client.get("/api/assisted/capabilities").json()["auto_fix"]["enabled"] is False
    monkeypatch.setenv("PONY_ENABLE_IMAGE_MASKER", "1")
    assert client.get("/api/assisted/capabilities").json()["auto_fix"]["enabled"] is True
    body = {"model": "wai", "prompt": "a lighthouse", "negative": "", "width": 832, "height": 1216, "steps": 25, "cfg": 6,
            "sampler": "euler", "scheduler": "normal", "seed": 3, "batch": 1, "autofix": True}
    r = client.post("/api/generate", json=body, headers=csrf(client))
    assert r.status_code == 200, r.text
