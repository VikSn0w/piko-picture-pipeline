"""Trash (restorable deletes) and automatic database backups."""

import datetime as dt
import os
import sqlite3
import time

from backend import config
from backend.conftest import enable_auth
from backend.services import maintenance, trash
from backend.test_evaluator import completed_job, csrf
from backend.test_references import other_user
from backend.test_revisions import job_row


def delete(client, job_id, image):
    return client.post(f"/api/generations/{job_id}/gallery", json={"image": image, "delete": True}, headers=csrf(client))


def test_delete_moves_the_file_to_the_trash_and_restore_brings_it_back(client):
    enable_auth(client)
    job_id, image = completed_job("admin")
    name = image.rsplit("/", 1)[-1]
    assert delete(client, job_id, image).status_code == 200
    assert not (config.OUTPUT / name).exists() and (config.TRASH / name).is_file()
    listed = client.get("/api/gallery/trash").json()
    assert listed["retention_days"] == config.TRASH_DAYS
    (item,) = listed["items"]
    assert (item["job_id"], item["image"]) == (job_id, image) and item["days_left"] > 6 and item["prompt"]
    assert client.get("/api/gallery/trash/image", params={"job_id": job_id, "image": image}).status_code == 200

    r = client.post("/api/gallery/trash/restore", json={"job_id": job_id, "image": image}, headers=csrf(client))
    assert r.status_code == 200, r.text
    assert (config.OUTPUT / name).is_file() and not (config.TRASH / name).exists()
    assert client.get("/api/gallery/trash").json()["items"] == []
    assert client.get(image).status_code == 200  # served again


def test_the_trash_is_private_and_forever_means_forever(client):
    enable_auth(client)
    job_id, image = completed_job("admin")
    delete(client, job_id, image)
    other_user(client)
    assert client.get("/api/gallery/trash").json()["items"] == []
    assert client.get("/api/gallery/trash/image", params={"job_id": job_id, "image": image}).status_code == 404
    assert client.post("/api/gallery/trash/restore", json={"job_id": job_id, "image": image}, headers=csrf(client)).status_code == 404
    client.post("/api/auth/logout", headers=csrf(client))
    from backend.conftest import ADMIN_PW
    client.post("/api/auth/login", json={"username": "admin", "password": ADMIN_PW})
    r = client.post("/api/gallery/trash/delete", json={"job_id": job_id, "image": image}, headers=csrf(client))
    assert r.status_code == 200, r.text
    assert client.get("/api/gallery/trash").json()["items"] == []
    assert client.post("/api/gallery/trash/restore", json={"job_id": job_id, "image": image}, headers=csrf(client)).status_code == 404


def test_expired_trash_is_purged_and_recent_trash_is_kept(client):
    enable_auth(client)
    old_job, old_image = completed_job("admin")
    new_job, new_image = completed_job("admin")
    delete(client, old_job, old_image)
    delete(client, new_job, new_image)
    with sqlite3.connect(config.DB) as db:
        db.execute("UPDATE image_gallery SET deleted_at=? WHERE job_id=?", (time.time() - (config.TRASH_DAYS + 1) * 86400, old_job))
    assert trash.purge_expired() == 1
    assert [i["job_id"] for i in client.get("/api/gallery/trash").json()["items"]] == [new_job]


def test_restore_refuses_to_overwrite(client):
    enable_auth(client)
    job_id, image = completed_job("admin")
    delete(client, job_id, image)
    (config.OUTPUT / image.rsplit("/", 1)[-1]).write_bytes(b"x")
    assert client.post("/api/gallery/trash/restore", json={"job_id": job_id, "image": image}, headers=csrf(client)).status_code == 409


def test_backup_is_a_verified_copy_and_is_taken_once_a_day(client):
    enable_auth(client)
    completed_job("admin")
    assert maintenance.last_backup_age_hours() is None
    done = maintenance.run_once()
    assert done["backup"] and maintenance.last_backup_age_hours() < 1
    copy = sqlite3.connect(config.DB_BACKUPS / done["backup"])
    assert copy.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert copy.execute("SELECT COUNT(*) FROM generations").fetchone()[0] == 1
    assert copy.execute("SELECT COUNT(*) FROM users").fetchone()[0] >= 1
    assert maintenance.run_once()["backup"] is None  # fresh: no second copy
    assert not list(config.DB_BACKUPS.glob("*.partial"))


def test_backup_retention_keeps_daily_and_weekly_copies(client):
    now = dt.datetime(2026, 12, 13, 4, 0)
    for days in range(0, 40):
        stamp = (now - dt.timedelta(days=days)).strftime("%Y%m%d-%H%M%S")
        (config.DB_BACKUPS / f"studio-{stamp}.sqlite3").write_bytes(b"x")
    removed = maintenance.prune_backups()
    kept = [p.name for p in maintenance.backup_files()]
    assert len(removed) + len(kept) == 40
    assert all(f"studio-{(now - dt.timedelta(days=d)).strftime('%Y%m%d')}" in " ".join(kept) for d in range(7))  # newest 7
    assert 7 < len(kept) <= 7 + config.BACKUP_KEEP_WEEKLY  # plus at most one per remaining week


def test_health_is_public_and_minimal(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert set(r.json()) == {"ok", "gpu_online", "last_backup_age_hours", "backup_stale"}
