"""Manual ComfyUI smoke test: submits two REAL generations to the GPU.

Not a pytest module (renamed from test_generation.py so collection can no
longer trigger it). It bypasses Pony Studio's queue and GPU gate, so run it
by hand only while Pony Studio is idle:

    .venv/bin/python backend/manual_comfyui_smoke.py
"""

import httpx
import time
from pathlib import Path

BASE = "http://127.0.0.1:18188"
OUTPUT = Path.home() / "apps/pony-studio/outputs"

OUTPUT.mkdir(parents=True, exist_ok=True)

models = {
    "pony": "ponyDiffusionV6XL.safetensors",
    "wai": "waiIllustriousSDXL_v170.safetensors"
}

def main():
    with httpx.Client(timeout=30) as client:
        for name, checkpoint in models.items():
            print(f"\nTesting {name}...", flush=True)

            workflow = {
                "1": {
                    "class_type": "CheckpointLoaderSimple",
                    "inputs": {"ckpt_name": checkpoint}
                },
                "2": {
                    "class_type": "CLIPTextEncode",
                    "inputs": {
                        "clip": ["1", 1],
                        "text": "a medieval castle above a mountain lake, detailed anime illustration, sunset, beautiful scenery"
                    }
                },
                "3": {
                    "class_type": "CLIPTextEncode",
                    "inputs": {
                        "clip": ["1", 1],
                        "text": "blurry, low quality, watermark"
                    }
                },
                "4": {
                    "class_type": "EmptyLatentImage",
                    "inputs": {
                        "width": 1024,
                        "height": 1024,
                        "batch_size": 1
                    }
                },
                "5": {
                    "class_type": "KSampler",
                    "inputs": {
                        "model": ["1", 0],
                        "positive": ["2", 0],
                        "negative": ["3", 0],
                        "latent_image": ["4", 0],
                        "seed": 123456,
                        "steps": 25,
                        "cfg": 6.0,
                        "sampler_name": "euler",
                        "scheduler": "normal",
                        "denoise": 1.0
                    }
                },
                "6": {
                    "class_type": "VAEDecode",
                    "inputs": {
                        "samples": ["5", 0],
                        "vae": ["1", 2]
                    }
                },
                "7": {
                    "class_type": "SaveImage",
                    "inputs": {
                        "images": ["6", 0],
                        "filename_prefix": f"studio_test_{name}"
                    }
                }
            }

            start = time.monotonic()

            response = client.post(
                BASE + "/prompt",
                json={"prompt": workflow}
            )
            response.raise_for_status()
            prompt_id = response.json()["prompt_id"]

            while time.monotonic() - start < 300:
                response = client.get(
                    BASE + f"/history/{prompt_id}"
                )
                response.raise_for_status()
                history = response.json()

                if prompt_id in history:
                    result = history[prompt_id]

                    if result.get("status", {}).get("status_str") == "error":
                        raise RuntimeError(result["status"])

                    images = result["outputs"]["7"]["images"]

                    for image in images:
                        response = client.get(
                            BASE + "/view",
                            params=image
                        )
                        response.raise_for_status()

                        path = OUTPUT / f"test_{name}.png"
                        path.write_bytes(response.content)

                        print(f"Saved: {path}")

                    print(f"Completed in {time.monotonic() - start:.2f}s")
                    break

                time.sleep(1)
            else:
                raise TimeoutError(f"{name}: generation timeout")

    print("\nAll generation tests completed.")


if __name__ == "__main__":
    main()
