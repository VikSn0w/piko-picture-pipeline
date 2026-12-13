import base64
import io
import json

from fastapi.testclient import TestClient
from PIL import Image

import server

SCORES = {"prompt_adherence": 8, "composition": 7, "lighting": 9, "color": 8,
          "detail": 6, "artifacts": 7, "coherence": 8}
VALID = {
    "observations": {"people": 0, "anomalies": ["extra finger on the left hand"], "mismatches": []},
    "scores": SCORES,
    "overall": 7, "confidence": 0.7, "summary": "Strong lighting, soft detail in the hands.",
    "issues": [{"category": "artifacts", "severity": "medium", "description": "Extra finger on the left hand."}],
}


def test_unknown_issue_category_is_mapped_not_rejected(monkeypatch):
    """Seen on the 4090: category "location" for "street instead of rooftop" made the whole report invalid."""
    report = {**VALID, "issues": [{"category": "location", "severity": "high", "description": "Street, not rooftop."}]}
    response, _ = evaluate(TestClient(server.app), {"image_b64": png_b64(), "prompt": "rooftop"},
                           monkeypatch, json.dumps(report))
    assert response.status_code == 200, response.text
    assert response.json()["issues"][0]["category"] == "prompt_adherence"


def test_invalid_issue_category_type_returns_bad_gateway(monkeypatch):
    report = {**VALID, "issues": [{"category": ["location"], "severity": "high", "description": "Street."}]}
    response, _ = evaluate(TestClient(server.app), {"image_b64": png_b64(), "prompt": "rooftop"},
                           monkeypatch, json.dumps(report))
    assert response.status_code == 502


def test_observations_are_required_and_come_first(monkeypatch):
    """Scores are generated after the observations; a report without them is invalid."""
    assert list(server.EvaluateResponse.model_fields)[0] == "observations"
    assert server.EVALUATION_PROMPT.index("observations:") < server.EVALUATION_PROMPT.index("scores:")
    without = {k: v for k, v in VALID.items() if k != "observations"}
    response, _ = evaluate(TestClient(server.app), {"image_b64": png_b64(), "prompt": "castle"},
                           monkeypatch, json.dumps(without))
    assert response.status_code == 502


def png_b64(size=(64, 48)):
    buffer = io.BytesIO()
    Image.new("RGB", size, (200, 120, 40)).save(buffer, "PNG")
    return base64.b64encode(buffer.getvalue()).decode()


def evaluate(client, body, monkeypatch, output):
    seen = {}

    def fake(image, req):
        seen["size"], seen["prompt"] = image.size, req.prompt
        return output

    monkeypatch.setattr(server, "generate_evaluation", fake)
    lease = client.post("/leases").json()["id"]
    return client.post(f"/leases/{lease}/evaluate", json=body), seen


def test_evaluation_returns_validated_report(monkeypatch):
    client = TestClient(server.app)
    response, seen = evaluate(client, {"image_b64": png_b64(), "prompt": "castle"}, monkeypatch,
                              "```json\n" + json.dumps(VALID) + "\n```")
    assert response.status_code == 200, response.text
    assert response.json()["scores"]["lighting"] == 9
    assert seen == {"size": (64, 48), "prompt": "castle"}
    assert client.get("/health").json()["busy"] is False


def test_evaluation_rejects_out_of_range_scores(monkeypatch):
    bad = {**VALID, "scores": {**SCORES, "detail": 11}}
    response, _ = evaluate(TestClient(server.app), {"image_b64": png_b64(), "prompt": "castle"},
                           monkeypatch, json.dumps(bad))
    assert response.status_code == 502


def test_evaluation_rejects_undecodable_image_before_inference(monkeypatch):
    response, seen = evaluate(TestClient(server.app), {"image_b64": base64.b64encode(b"not an image").decode(),
                              "prompt": "castle"}, monkeypatch, json.dumps(VALID))
    assert response.status_code == 422
    assert seen == {}


def test_evaluation_and_proposal_share_one_lease():
    client = TestClient(server.app)
    lease = client.post("/leases").json()["id"]
    assert client.delete(f"/leases/{lease}").status_code == 204
    response = client.post(f"/leases/{lease}/evaluate", json={"image_b64": png_b64(), "prompt": "castle"})
    assert response.status_code == 409
