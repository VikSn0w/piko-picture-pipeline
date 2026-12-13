"""Shared fixtures: the FastAPI app against a throwaway DB and outputs dir.

Never touches data/studio.sqlite3 or outputs/: the module-level DB/OUTPUT
paths are monkeypatched before the app's lifespan creates the schema, and the
ComfyUI/telemetry workers are replaced so no test talks to the GPU node.
"""

import asyncio

import pytest
from fastapi.testclient import TestClient

ADMIN_PW = "test-admin-pw"


@pytest.fixture()
def client(tmp_path, monkeypatch):
    from argon2 import PasswordHasher

    import backend.auth as auth
    import backend.config as pony_config
    import backend.main as main

    async def idle_worker(*_args):
        await asyncio.Event().wait()

    db_path = tmp_path / "studio.sqlite3"
    output_dir = tmp_path / "outputs"
    output_dir.mkdir()
    mask_dir = tmp_path / "masks"
    mask_dir.mkdir()
    reference_dir = tmp_path / "references"
    reference_dir.mkdir()
    monkeypatch.setattr(auth, "DB", db_path)
    monkeypatch.setattr(pony_config, "DB", db_path)
    monkeypatch.setattr(pony_config, "OUTPUT", output_dir)
    monkeypatch.setattr(pony_config, "MASKS", mask_dir)
    monkeypatch.setattr(pony_config, "REFERENCES", reference_dir)
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    monkeypatch.setattr(pony_config, "UPLOADS", upload_dir)
    trash_dir, backup_dir = tmp_path / "trash", tmp_path / "db-backups"
    trash_dir.mkdir()
    backup_dir.mkdir()
    monkeypatch.setattr(pony_config, "TRASH", trash_dir)
    monkeypatch.setattr(pony_config, "DB_BACKUPS", backup_dir)
    from backend.services import maintenance
    from backend.services import autofix
    monkeypatch.setattr(autofix, "worker", idle_worker)  # tests call tick()/process() themselves
    monkeypatch.setattr(maintenance, "worker", idle_worker)  # tests call run_once() themselves
    monkeypatch.setattr(main, "queue_worker", idle_worker)
    monkeypatch.setattr(main, "telemetry_worker", idle_worker)
    monkeypatch.setattr(main, "progress_worker", idle_worker)
    for flag in ("PONY_ENABLE_PROMPT_WORKER", "PONY_ENABLE_IMAGE_EVALUATOR", "PONY_ENABLE_IMAGE_MASKER"):
        monkeypatch.delenv(flag, raising=False)
    auth._login_attempts.clear()
    with TestClient(main.app, base_url="https://testserver") as c:
        # bootstrap_admin() printed a random password; reset it to a known one.
        with auth.connect() as db:
            db.execute("UPDATE users SET password_hash=? WHERE username='admin'",
                       (PasswordHasher().hash(ADMIN_PW),))
        yield c
    auth._login_attempts.clear()


def enable_auth(client):
    """Log in as the bootstrap admin and switch the multi-user login wall on."""
    r = client.post("/api/auth/login", json={"username": "admin", "password": ADMIN_PW})
    assert r.status_code == 200, r.text
    r = client.post("/api/admin/auth/flag", json={"enabled": True},
                    headers={"x-csrf-token": client.cookies.get("pony_csrf")})
    assert r.status_code == 200, r.text
