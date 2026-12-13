"""Backward-compatible shim: backend.generation used to be a 1100+ line
monolith. It is now split into backend.config/state/database/models and
backend.services.{comfyui,gallery} + backend.routers.{generations,images}
(see ARCHITECTURE.md). This module re-exports the names external code
(backend.main) still imports, so nothing outside this package had to
change. backend/test_auth.py imports backend.config directly for its
DB/OUTPUT overrides rather than going through this shim.
"""

from backend.database import connect  # noqa: F401 (re-exported for callers)
from backend.routers.generations import router  # noqa: F401
from backend.routers.images import images_router  # noqa: F401
from backend.services.comfyui import queue_worker, telemetry_worker, progress_worker, is_busy  # noqa: F401
from backend.services.gallery import snapshot, history, enqueue, get_source  # noqa: F401
