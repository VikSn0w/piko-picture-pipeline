"""Generation budget: total pixels per job (width x height x batch)."""

import pytest

from backend.conftest import enable_auth
from backend.test_evaluator import csrf


def generate(client, **settings):
    body = {"model": "wai", "prompt": "test", **settings}
    return client.post("/api/generate", json=body, headers=csrf(client))


@pytest.mark.parametrize("width,height,batch", [
    (1024, 1024, 4),   # previous limit
    (1536, 1024, 4),   # measured on the RTX 4090: 6.3 MP
    (1536, 1536, 3),
    (2048, 1024, 4),   # measured peak 22.3 GiB of 24: the limit
])
def test_measured_budget_is_accepted(client, width, height, batch):
    enable_auth(client)
    assert generate(client, width=width, height=height, batch=batch).status_code == 200


@pytest.mark.parametrize("width,height,batch", [(1536, 1536, 4), (2048, 2048, 3)])
def test_over_budget_is_rejected_with_the_numbers(client, width, height, batch):
    enable_auth(client)
    r = generate(client, width=width, height=height, batch=batch)
    assert r.status_code == 422
    detail = r.json()["detail"]
    assert "8.4" in detail and f"{width * height * batch / 1e6:.1f}" in detail


@pytest.mark.parametrize("model", ["lustify", "klein", "zimage"])
def test_photo_checkpoints_are_accepted_and_unknown_ones_rejected(client, model):
    enable_auth(client)
    assert generate(client, model=model).status_code == 200
    assert generate(client, model="not-a-model").status_code == 422
    assert generate(client, model="realvis").status_code == 422  # removed checkpoints are refused like unknown ones


def test_res_multistep_sampler_is_accepted_for_generation_and_revision(client):
    from backend.models import Generation, ReferenceGeneration

    assert Generation(model="zimage", prompt="x", sampler="res_multistep").sampler == "res_multistep"
    assert "res_multistep" in str(ReferenceGeneration.model_fields["sampler"].annotation)
    with pytest.raises(ValueError):
        Generation(prompt="x", sampler="res_multisteps")  # ComfyUI's name is res_multistep
