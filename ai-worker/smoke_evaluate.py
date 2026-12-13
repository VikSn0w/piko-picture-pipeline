"""Real Image Evaluator inference on the GPU node, on a temporary loopback worker.

Usage (GPU node, Pony Studio idle): .venv/bin/python smoke_evaluate.py payloads.json
payloads.json: list of {"label", "image_b64", "prompt", "negative"}.
"""

import json
import os
import socket
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import Request, urlopen


def request(url, body=None, timeout=4):
    data = json.dumps(body).encode() if body is not None else None
    with urlopen(Request(url, data, {"Content-Type": "application/json"}), timeout=timeout) as r:
        return json.load(r)


def vram():
    out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                         capture_output=True, text=True, check=True)
    return int(out.stdout.strip())


def main():
    payloads = json.loads(open(sys.argv[1]).read())
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    env = {**os.environ, "HF_HUB_OFFLINE": "1", "USE_HUB_KERNELS": "NO", "HF_HUB_DISABLE_PROGRESS_BARS": "1"}
    worker = subprocess.Popen([sys.executable, "-m", "uvicorn", "server:app", "--host", "127.0.0.1",
                               "--port", str(port), "--no-access-log", "--log-level", "warning"], env=env)
    try:
        for _ in range(50):
            try:
                assert request(base + "/health")["vl_model_present"]
                break
            except URLError:
                time.sleep(0.2)
        before = vram()
        print("VRAM before:", before, "MiB", flush=True)
        for p in payloads:
            q = request("http://127.0.0.1:8188/queue")
            if q["queue_running"] or q["queue_pending"]:
                raise RuntimeError("ComfyUI busy: aborted")
            lease = request(base + "/leases", {})["id"]
            started = time.monotonic()
            report = request(base + f"/leases/{lease}/evaluate",
                             {k: p[k] for k in ("image_b64", "prompt", "negative")}, timeout=150)
            print(f"[{p['label']}] {time.monotonic() - started:.1f}s", json.dumps(report), flush=True)
        after = vram()
        print("VRAM after:", after, "MiB; worker busy:", request(base + "/health")["busy"], flush=True)
        # The worker must give the model's memory back between requests (CUDA context ~0.5 GB is fine).
        assert after - before < 1024, f"worker kept {after - before} MiB of VRAM after evaluation"
    finally:
        worker.terminate()
        worker.wait(timeout=15)


if __name__ == "__main__":
    main()
