"""In-memory state shared between the queue worker, the ComfyUI progress
WebSocket and the HTTP/WS routes. Kept in its own module (instead of living
on backend.generation or backend.services.comfyui) so unrelated services can
read it without creating an import cycle.

`gpu_state` is reassigned wholesale by telemetry_worker, so every reader
must access it as `state.gpu_state` (module attribute lookup) rather than
`from backend.state import gpu_state`, or it would keep pointing at the
stale dict from import time. `progress_data` and `missing_since` are only
ever mutated in place (setdefault/pop/clear/__setitem__), so importing them
by name is safe.
"""

import logging

log = logging.getLogger("pony.queue")

gpu_state: dict = {"online": False}
missing_since: dict = {}
progress_data: dict = {}

ACTIVE = ("waiting", "dispatching", "queued", "running")
