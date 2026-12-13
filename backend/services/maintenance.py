"""Housekeeping inside the app (no extra systemd units): daily database backup and trash purge.

The backup uses SQLite's online backup API, so it is consistent while the service runs; the copy is checked
with `PRAGMA integrity_check` before it counts. Retention keeps the newest daily copies plus one per week.
"""

import asyncio
import datetime as dt
import sqlite3
import time

from backend import config, state
from backend.services import trash

PREFIX, SUFFIX = "studio-", ".sqlite3"
CHECK_EVERY = 3600


def backup_files() -> list:
    return sorted(config.DB_BACKUPS.glob(f"{PREFIX}*{SUFFIX}"))


def last_backup_age_hours(now: float | None = None) -> float | None:
    files = backup_files()
    if not files:
        return None
    return round(((time.time() if now is None else now) - files[-1].stat().st_mtime) / 3600, 1)


def backup_database(now: dt.datetime | None = None) -> str:
    """One verified copy of the database; returns its file name. Raises if the copy fails its check."""
    stamp = (now or dt.datetime.now()).strftime("%Y%m%d-%H%M%S")
    target = config.DB_BACKUPS / f"{PREFIX}{stamp}{SUFFIX}"
    partial = target.with_suffix(".partial")
    source = sqlite3.connect(f"file:{config.DB}?mode=ro", uri=True)
    try:
        copy = sqlite3.connect(partial)
        try:
            source.backup(copy)
        finally:
            copy.close()
    finally:
        source.close()
    check = sqlite3.connect(partial)
    try:
        result = check.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        check.close()
    if result != "ok":
        partial.unlink(missing_ok=True)
        raise RuntimeError(f"Backup failed its integrity check: {result}")
    partial.replace(target)
    prune_backups()
    return target.name


def prune_backups() -> list[str]:
    """Keeps the newest BACKUP_KEEP_DAILY copies and the newest copy of each of the last BACKUP_KEEP_WEEKLY weeks."""
    files = backup_files()
    keep = set(files[-config.BACKUP_KEEP_DAILY:])
    weeks: dict[tuple[int, int], object] = {}
    for path in files:
        stamp = dt.datetime.strptime(path.name[len(PREFIX):-len(SUFFIX)], "%Y%m%d-%H%M%S")
        weeks[stamp.isocalendar()[:2]] = path  # files are sorted: the last one of each week wins
    keep |= {path for _, path in sorted(weeks.items())[-config.BACKUP_KEEP_WEEKLY:]}
    removed = [path.name for path in files if path not in keep]
    for path in files:
        if path not in keep:
            path.unlink(missing_ok=True)
    return removed


def run_once() -> dict:
    """The housekeeping tick: a backup if the last one is over a day old, and the trash purge."""
    done = {"backup": None, "purged": 0}
    age = last_backup_age_hours()
    if age is None or age >= 24:
        done["backup"] = backup_database()
    done["purged"] = trash.purge_expired()
    return done


async def worker() -> None:
    while True:
        try:
            await asyncio.to_thread(run_once)
        except Exception as exc:  # never takes the app down; the health endpoint shows a stale backup
            print(f"housekeeping failed: {exc}")
        await asyncio.sleep(CHECK_EVERY)


def health() -> dict:
    age = last_backup_age_hours()
    return {
        "ok": True,
        "gpu_online": bool(state.gpu_state.get("online")),
        "last_backup_age_hours": age,
        "backup_stale": age is None or age > 48,
    }
