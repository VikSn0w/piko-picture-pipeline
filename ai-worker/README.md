# Piko Picture Pipeline Prompt Generator — GPU worker

`server.py` serves an internal lease protocol: `POST /leases` reserves a single-use token; `POST /leases/{id}/propose` takes `description` and `model` (`pony` or `wai`) and returns a validated SDXL proposal; `POST /leases/{id}/persona` takes `idea` (up to 600 characters) and `kind` (`person` or `character`) and returns the blocks of a character sheet (`name`, `age`, `identity`, `body`, `outfit`, `avoid`; `age` is 18 or more for a person and `null` for a character). `DELETE /leases/{id}` invalidates an unused token or acknowledges finished work (`204`); if that token is still running it returns `409`. No request enqueues images or writes to the studio database on the GPU node.

The GPU node runs the isolated environment at `~/AI/pony-ai-worker/.venv`, with PyTorch `2.14.1+cu130`, Transformers `5.27.0`, and the local BF16 checkpoint `Qwen/Qwen3-4B-Instruct-2507` under `models/Qwen3-4B-Instruct`. The model is loaded per request and released afterwards, so the worker holds no VRAM between proposals. `HF_HUB_OFFLINE=1` and `USE_HUB_KERNELS=NO` keep inference local. The app and its unit tests can be imported without Torch on the application host; IDE diagnostics for the GPU imports there are expected.

## Deployment

- **GPU node**: `pony-ai-worker.service` (in this directory) is a system unit like `comfyui.service`: it starts at boot without a login and listens only on `127.0.0.1:8189`.
- **Serverino**: `pony-ai-worker-tunnel.service` (user unit; linger is enabled there) forwards `127.0.0.1:18189` to the worker. Never expose either port via Tailscale serve/funnel.
- **Backend**: `PONY_ENABLE_PROMPT_WORKER=1` in `pony-studio.service` enables `POST /api/assisted/prompts`, which also requires multi-user auth. Recovery starts if the flag is set or an unresolved lease exists, so disabling new proposals does not abandon a pending reservation.

Installing the system unit requires sudo on the GPU node. Remove the user unit first, or both bind port 8189:

```bash
systemctl --user disable --now pony-ai-worker.service
rm ~/.config/systemd/user/pony-ai-worker.service && systemctl --user daemon-reload
sudo install -m 644 ~/AI/pony-ai-worker/pony-ai-worker.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now pony-ai-worker.service
curl -s http://127.0.0.1:8189/health   # {"busy":false,"model_present":true,...}
```

Worker updates: copy `server.py` to the GPU node, then `systemctl restart pony-ai-worker.service` (no sudo) once `50-pony-ai-worker.rules` is installed. That polkit rule grants the worker's user start/stop/restart of this one unit only, without enable/disable, other units, or unit-file edits:

```bash
sudo install -m 644 ~/AI/pony-ai-worker/50-pony-ai-worker.rules /etc/polkit-1/rules.d/
```

Restart only while `/health` reports `"busy": false`.

## Checks

- `smoke.py`: real inference for two briefs, plus a disconnect during inference (release refused with `409` while running, `204` afterwards). Run on the GPU node with Pony Studio idle, as `.venv/bin/python smoke.py`; it starts and stops its own loopback server.
- `check_notes_language.py`: `notes` must be in the brief's language and must not echo the brief. A 4B model does not follow "same language as the brief" reliably, so `server.py` detects Italian/English and names the language explicitly.
- `test_recovery.py` (Serverino: `.venv/bin/python -m pytest ai-worker/test_recovery.py`): disconnect over a real loopback socket, with temporary SQLite and simulated inference/ComfyUI.

The backend persists the lease and worker URL in `prompt_worker_lease` before submitting inference. The dispatcher defers new image jobs until that record is released, even after a timeout or backend restart; `recovery_worker()` retries release and never clears it on a network error, a different URL, or `409`. Run one backend process and one worker; direct submissions to ComfyUI bypass this coordination.
