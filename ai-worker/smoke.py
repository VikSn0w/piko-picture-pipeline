"""Run on the GPU node with the worker's Python, while Pony Studio is idle."""

import json
import os
import socket
import subprocess
import sys
import time
from http.client import HTTPConnection
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def request(url, body=None):
    req = Request(url, json.dumps(body).encode() if body is not None else None, {"Content-Type": "application/json"})
    with urlopen(req, timeout=115 if body else 4) as response:
        return json.load(response)


def main():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    env = {**os.environ, "HF_HUB_OFFLINE": "1", "USE_HUB_KERNELS": "NO", "HF_HUB_DISABLE_PROGRESS_BARS": "1"}
    worker = subprocess.Popen([sys.executable, "-m", "uvicorn", "server:app", "--host", "127.0.0.1", "--port", str(port), "--no-access-log"], env=env)
    try:
        for _ in range(50):
            if worker.poll() is not None:
                raise RuntimeError("Preview exited")
            try:
                assert request(base + "/health")["model_present"]
                break
            except URLError:
                time.sleep(0.2)
        else:
            raise RuntimeError("Preview not ready")
        for model, brief in [
            ("pony", "Un castello medievale al tramonto, acquerello, palette calda"),
            ("wai", "An art nouveau botanical poster with white irises and a teal border"),
        ]:
            queue = request("http://127.0.0.1:8188/queue")
            if queue["queue_running"] or queue["queue_pending"]:
                raise RuntimeError("ComfyUI busy: smoke test aborted")
            started = time.monotonic()
            lease = request(base + "/leases", {})["id"]
            result = request(base + f"/leases/{lease}/propose", {"model": model, "description": brief})
            assert result["subject"] and len(result["variants"]) == 2
            print(model, round(time.monotonic() - started, 1), "seconds:", json.dumps(result, ensure_ascii=False), flush=True)
        assert request(base + "/health")["busy"] is False
        queue = request("http://127.0.0.1:8188/queue")
        if queue["queue_running"] or queue["queue_pending"]:
            raise RuntimeError("ComfyUI busy: disconnect check aborted")
        lease = request(base + "/leases", {})["id"]
        conn = HTTPConnection("127.0.0.1", port, timeout=4)
        try:
            conn.request("POST", f"/leases/{lease}/propose", '{"description":"An autumn landscape in oils"}', {"Content-Type": "application/json"})
            for _ in range(50):
                if request(base + "/health")["busy"]:
                    break
                time.sleep(0.05)
            else:
                raise RuntimeError("Inference never started")
        finally:
            conn.close()

        release = Request(base + f"/leases/{lease}", method="DELETE")
        saw_running = False
        deadline = time.monotonic() + 110
        while time.monotonic() < deadline:
            try:
                with urlopen(release, timeout=4) as response:
                    assert response.status == 204 and saw_running
                    print("Disconnected request: release refused while running (409), then confirmed (204)", flush=True)
                    break
            except HTTPError as exc:
                with exc:
                    if exc.code != 409:
                        raise
                saw_running = True
                time.sleep(0.25)
        else:
            raise RuntimeError("Lease did not clear")
    finally:
        worker.terminate()
        try:
            worker.wait(timeout=10)
        except subprocess.TimeoutExpired:
            worker.kill()
            worker.wait()


if __name__ == "__main__":
    main()
