from pathlib import Path
import asyncio
import httpx
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent.parent
COMFY = "http://127.0.0.1:18188"


from contextlib import asynccontextmanager
from backend import config  # first: loads .env before anything reads the environment
from backend.config import ADMIN_USERNAME
from backend.generation import queue_worker, telemetry_worker, progress_worker, is_busy
from backend.auth import current_user, init_db, bootstrap_admin
from backend.database import init_schema
from backend.routers.assisted import router as assisted_router
from backend.routers.references import router as references_router
from backend.routers.maintenance import router as maintenance_router
from backend.routers.personas import router as personas_router
from backend.routers.recipes import router as recipes_router
from backend.services import prompt_worker
from backend.services.gpu_manager import gpu_manager
from backend.services import autofix, maintenance
from backend.services.thumbnails import ThumbnailPrewarmer


@asynccontextmanager
async def lifespan(app):
    init_schema()
    init_db()
    fresh_password = bootstrap_admin()
    if fresh_password:
        # Printed once to the service log at first boot only; never persisted
        # in plaintext anywhere else. journalctl --user -u pony-studio shows it.
        print(
            "=" * 60 + "\n"
            f"PIKO PICTURE PIPELINE: admin account '{ADMIN_USERNAME}' created.\n"
            f"Temporary password: {fresh_password}\n"
            "Change it on first login (must_change_password is set).\n"
            + "=" * 60
        )

    gpu_manager.set_comfyui_busy_check(is_busy)
    gpu_manager.start()

    prewarmer = ThumbnailPrewarmer()
    tasks = [
        asyncio.create_task(queue_worker(prewarmer)),
        asyncio.create_task(prewarmer.run()),
        asyncio.create_task(progress_worker()),
        asyncio.create_task(telemetry_worker(_read_gpu)),
        asyncio.create_task(maintenance.worker()),
        asyncio.create_task(autofix.worker()),
    ]
    if (prompt_worker.enabled() or prompt_worker.evaluator_enabled()
            or prompt_worker.masker_enabled() or prompt_worker.pending()):
        tasks.append(asyncio.create_task(prompt_worker.recovery_worker(prompt_worker.WORKER_URL)))

    try:
        yield
    finally:
        for task in tasks:
            task.cancel()

        await asyncio.gather(
            *tasks, return_exceptions=True
        )
        await gpu_manager.stop()


app = FastAPI(
    title="Piko Picture Pipeline",
    version="2.0.0", lifespan=lifespan
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    # Self-hosted, single-origin app: no external scripts/styles/fonts needed.
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data:; "
        "style-src 'self' 'unsafe-inline'; script-src 'self'; "
        "connect-src 'self' ws: wss:; frame-ancestors 'none'"
    )
    return response


async def comfy_get(path):
    async with httpx.AsyncClient(timeout=5) as client:
        response = await client.get(COMFY + path)
        response.raise_for_status()
        return response.json()


@app.get("/api/status")
async def status(user: dict = Depends(current_user)):
    try:
        stats = await comfy_get("/system_stats")
        return {
            "online": True,
            "backend": "comfyui",
            "system": stats["system"],
            "devices": stats["devices"]
        }
    except (httpx.HTTPError, KeyError):
        return {
            "online": False,
            "backend": "unreachable",
            "devices": []
        }


@app.get("/api/models")
async def models(user: dict = Depends(current_user)):
    try:
        info = await comfy_get(
            "/object_info/CheckpointLoaderSimple"
        )
        names = info["CheckpointLoaderSimple"][
            "input"]["required"]["ckpt_name"][0]

        return {"models": names}
    except (httpx.HTTPError, KeyError, IndexError):
        raise HTTPException(
            503, "GPU backend unavailable"
        )


@app.get("/api/queue")
async def queue(user: dict = Depends(current_user)):
    try:
        return await comfy_get("/queue")
    except httpx.HTTPError:
        raise HTTPException(
            503, "GPU backend unavailable"
        )


async def _read_gpu():
    command = [
        "/usr/bin/ssh",
        "-o", "BatchMode=yes",
        "-o", "StrictHostKeyChecking=yes",
        "-o", "ConnectTimeout=3",
        config.GPU_SSH_HOST,
        "nvidia-smi --query-gpu=name,temperature.gpu,"
        "power.draw,power.limit,utilization.gpu,"
        "memory.used,memory.total "
        "--format=csv,noheader,nounits"
    ]

    try:
        process = await asyncio.create_subprocess_exec(
            *command,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE
        )

        try:
            stdout, stderr = await asyncio.wait_for(
                process.communicate(), timeout=8
            )
        except asyncio.TimeoutError:
            process.kill()
            await process.wait()
            raise

        if process.returncode:
            raise RuntimeError("GPU unavailable")

        values = stdout.decode().strip().split(",")
        return {
            "online": True,
            "name": values[0].strip(),
            "temperature": float(values[1]),
            "power": float(values[2]),
            "power_limit": float(values[3]),
            "utilization": float(values[4]),
            "memory_used": float(values[5]),
            "memory_total": float(values[6])
        }

    except (RuntimeError, asyncio.TimeoutError,
            ValueError, IndexError, OSError):
        return {"online": False}


@app.get("/api/gpu")
async def gpu(user: dict = Depends(current_user)):
    return await _read_gpu()



from backend.generation import router as generation_router, images_router
from backend.auth import router as auth_router, admin_router

app.include_router(generation_router)
app.include_router(assisted_router)
app.include_router(references_router)
app.include_router(maintenance_router)
app.include_router(recipes_router)
app.include_router(personas_router)
app.include_router(images_router)
app.include_router(auth_router)
app.include_router(admin_router)

# NOTE: the old unauthenticated StaticFiles mount on /images was removed.
# backend.generation.serve_image (images_router) now gates every image
# behind current_user + per-owner ACL before streaming the file.

dist = ROOT / "frontend" / "dist"

if dist.exists():
    app.mount(
        "/", StaticFiles(directory=dist, html=True),
        name="frontend"
    )
