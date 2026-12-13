"""Check the language of `notes` against real inference. Run on the GPU node."""

import json
import os
import socket
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import Request, urlopen

BRIEFS = [
    ("it", "Un castello medievale al tramonto, acquerello, palette calda"),
    ("it", "Ritratto di una volpe in un bosco innevato, stile illustrazione per bambini"),
    ("en", "An art nouveau botanical poster with white irises and a teal border"),
]
ITALIAN = {"il", "lo", "la", "le", "gli", "di", "del", "della", "per", "con", "che", "una", "un", "e", "è", "nel", "alla", "ai", "adatto", "stile", "colori", "toni"}
ENGLISH = {"the", "a", "an", "of", "for", "with", "and", "is", "in", "to", "style", "colors", "tones", "soft", "use"}


def language(text):
    words = set(text.lower().replace(",", " ").replace(".", " ").split())
    it, en = len(ITALIAN & words), len(ENGLISH & words)
    return "it" if it > en else "en" if en > it else "?"


def request(url, body=None):
    data = json.dumps(body).encode() if body is not None else None
    with urlopen(Request(url, data, {"Content-Type": "application/json"}), timeout=115) as r:
        return json.load(r)


def main():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    env = {**os.environ, "HF_HUB_OFFLINE": "1", "USE_HUB_KERNELS": "NO", "HF_HUB_DISABLE_PROGRESS_BARS": "1"}
    worker = subprocess.Popen([sys.executable, "-m", "uvicorn", "server:app", "--host", "127.0.0.1",
                               "--port", str(port), "--no-access-log", "--log-level", "warning"], env=env)
    failures = 0
    try:
        for _ in range(50):
            try:
                request(base + "/health")
                break
            except URLError:
                time.sleep(0.2)
        for lang, brief in BRIEFS:
            q = request("http://127.0.0.1:8188/queue")
            if q["queue_running"] or q["queue_pending"]:
                raise RuntimeError("ComfyUI busy: aborted")
            lease = request(base + "/leases", {})["id"]
            notes = request(base + f"/leases/{lease}/propose", {"description": brief})["notes"]
            ok = language(notes) == lang and notes.strip(" .").lower() != brief.strip(" .").lower()
            failures += not ok
            print(f"[{'OK' if ok else 'FAIL'}] {lang}: {notes}", flush=True)
    finally:
        worker.terminate()
        worker.wait(timeout=10)
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
