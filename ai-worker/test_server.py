import json

from fastapi.testclient import TestClient

import server


def test_brief_language_detection():
    assert server.brief_language('Un castello medievale al tramonto, acquerello, palette calda') == 'Italian'
    assert server.brief_language('Ritratto di una volpe in un bosco innevato, stile illustrazione per bambini') == 'Italian'
    assert server.brief_language('An art nouveau botanical poster with white irises and a teal border') == 'English'
    assert server.brief_language('castle') == 'English'  # no signal: default to English


def test_releasing_running_lease_requires_worker_completion(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    started, finish = Event(), Event()

    def generate(_):
        started.set()
        assert finish.wait(5)
        return '{}'

    monkeypatch.setattr(server, 'generate', generate)
    with TestClient(server.app) as client, ThreadPoolExecutor(1) as pool:
        lease = client.post('/leases').json()['id']
        path = f'/leases/{lease}'
        run = pool.submit(client.post, path + '/propose', json={'description': 'Castle'})
        try:
            assert started.wait(5)
            assert client.delete(path).status_code == 409
        finally:
            finish.set()
        assert run.result(timeout=5).status_code == 502
        assert client.delete(path).status_code == 204
        assert client.post(path + '/propose', json={'description': 'Castle'}).status_code == 409


def test_release_invalidates_a_request_that_has_not_started():
    with TestClient(server.app) as client:
        lease = client.post('/leases').json()['id']
        path = f'/leases/{lease}'
        assert client.delete(path).status_code == 204
        assert client.post(path + '/propose', json={'description': 'Castle'}).status_code == 409


DRAFT = ('{"female":0,"male":0,"subjects":["castle"],"details":[],"action":[],"setting":["hill"],'
         '"time_weather":["dusk"],"framing":["wide shot"],"lighting":["warm lighting"],"medium":"",'
         '"style":"painterly","aspect":"landscape","avoid":["text"],"alt_lighting":["moonlight"],'
         '"alt_framing":["from below"],"notes":"Luce calda."}')


def test_proposal_rejects_out_of_range_fields(monkeypatch):
    bad = DRAFT.replace('"landscape"', '"panorama"')
    monkeypatch.setattr(server, 'generate', lambda _: bad, raising=False)
    client = TestClient(server.app)
    lease = client.post('/leases').json()['id']
    response = client.post(f'/leases/{lease}/propose', json={'description': 'A castle'})
    assert response.status_code == 502
    assert 'panorama' not in response.text


def test_proposal_returns_validated_draft_only(monkeypatch):
    monkeypatch.setattr(server, 'generate', lambda _: '```json\n' + DRAFT + '\n```', raising=False)
    client = TestClient(server.app)
    lease = client.post('/leases').json()['id']
    response = client.post(f'/leases/{lease}/propose', json={'description': 'Un castello', 'model': 'wai'})
    assert response.status_code == 200
    assert response.json() == json.loads(DRAFT)


def test_prompt_example_is_a_valid_draft():
    """The few-shot example in the system prompt must itself satisfy the schema."""
    for safe in (True, False):
        prompt = server.system_prompt(safe)
        server.PromptDraft.model_validate_json(prompt.split("Example answer: ", 1)[1])
        for rule in ("Never write people counts", "never drop, generalize or contradict", "explicitly asks to leave out"):
            assert rule in prompt


REFINE_DRAFT = '{"remove":["rooftop"],"add_positive":["city street"],"add_negative":["extra fingers"],"notes":"Street, not rooftop."}'
REFINE_BODY = {'prompt': '1girl, rooftop, rain', 'negative': 'blurry', 'model': 'wai',
               'findings': ['Rooftop instead of street.', 'Six fingers on the left hand.']}


def test_refine_returns_validated_tag_edits(monkeypatch):
    seen = []
    monkeypatch.setattr(server, 'generate_refinement', lambda req: seen.append(req) or REFINE_DRAFT, raising=False)
    client = TestClient(server.app)
    lease = client.post('/leases').json()['id']
    response = client.post(f'/leases/{lease}/refine', json=REFINE_BODY)
    assert response.status_code == 200, response.text
    assert response.json()['remove'] == ['rooftop'] and response.json()['add_negative'] == ['extra fingers']
    assert seen[0].findings[0] == 'Rooftop instead of street.'
    assert client.post(f'/leases/{lease}/refine', json=REFINE_BODY).status_code == 409  # lease is single-use


def test_refine_rejects_invalid_model_output_and_oversized_findings(monkeypatch):
    monkeypatch.setattr(server, 'generate_refinement', lambda req: '{"remove": "rooftop"}', raising=False)
    client = TestClient(server.app)
    lease = client.post('/leases').json()['id']
    assert client.post(f'/leases/{lease}/refine', json=REFINE_BODY).status_code == 502
    lease = client.post('/leases').json()['id']
    assert client.post(f'/leases/{lease}/refine', json={**REFINE_BODY, 'findings': ['x'] * 13}).status_code == 422


def test_worker_accepts_exactly_the_studio_checkpoints():
    from typing import get_args

    from backend.models import ModelId

    for model_class in (server.ProposeRequest, server.RefineRequest):
        assert set(get_args(model_class.model_fields["model"].annotation)) == set(get_args(ModelId))


def test_system_prompt_follows_the_safe_switch():
    safe, free = server.system_prompt(True), server.system_prompt(False)
    assert "non-explicit" in safe and "never write" in safe.lower() and "nsfw" in safe
    assert "non-explicit" not in free and "adult" in free.lower()
    assert free.count("\n") == safe.count("\n") or "nsfw" in free  # same JSON contract, only the content rules differ
    assert free.split("Example brief")[1] == safe.split("Example brief")[1]
    assert server.ProposeRequest.model_fields["safe"].default is True


def test_health_reports_the_stage_of_a_running_lease():
    """"loading" until the model is on the GPU, then "running"; None again once the lease is done."""
    from uuid import UUID

    seen = []
    client = TestClient(server.app)
    lease = client.post("/leases").json()["id"]

    def run():
        seen.append(client.get("/health").json()["stage"])
        server._set_stage("running")
        seen.append(client.get("/health").json()["stage"])
        return "done"

    assert client.get("/health").json()["stage"] is None
    assert server._run_leased(UUID(lease), run) == "done"
    assert seen == ["loading", "running"]
    assert client.get("/health").json()["stage"] is None and client.get("/health").json()["busy"] is False


PERSONA_BODY = {'idea': 'un gattino cavaliere con armatura', 'kind': 'character'}
PERSONA_CHARACTER = ('{"name": "Kitty", "age": null, "identity": "a cream kitten", "body": "tiny", '
                     '"outfit": "silver armour", "avoid": "no helmet"}')
PERSONA_PERSON = ('{"name": "Maelle", "age": 44, "identity": "Maelle, a clearly adult 44-year-old woman", '
                  '"body": "broad shoulders", "outfit": "", "avoid": ""}')


def test_persona_draft_returns_the_validated_sheet(monkeypatch):
    seen = []
    monkeypatch.setattr(server, 'generate_persona', lambda req: seen.append(req) or PERSONA_CHARACTER, raising=False)
    client = TestClient(server.app)
    lease = client.post('/leases').json()['id']
    response = client.post(f'/leases/{lease}/persona', json=PERSONA_BODY)
    assert response.status_code == 200, response.text
    assert response.json()['name'] == 'Kitty' and response.json()['age'] is None and seen[0].kind == 'character'
    assert client.post(f'/leases/{lease}/persona', json=PERSONA_BODY).status_code == 409  # lease is single-use


def test_persona_draft_rejects_an_age_that_does_not_match_the_kind(monkeypatch):
    client = TestClient(server.app)
    for kind, text in (('person', PERSONA_CHARACTER), ('character', PERSONA_PERSON)):
        monkeypatch.setattr(server, 'generate_persona', lambda req, text=text: text, raising=False)
        lease = client.post('/leases').json()['id']
        assert client.post(f'/leases/{lease}/persona', json={**PERSONA_BODY, 'kind': kind}).status_code == 502


def test_persona_draft_never_accepts_a_minor_age_or_invalid_json(monkeypatch):
    client = TestClient(server.app)
    for text in (PERSONA_PERSON.replace('44', '17'), 'not json', '{"name": "x"}'):
        monkeypatch.setattr(server, 'generate_persona', lambda req, text=text: text, raising=False)
        lease = client.post('/leases').json()['id']
        assert client.post(f'/leases/{lease}/persona', json={**PERSONA_BODY, 'kind': 'person'}).status_code == 502
    lease = client.post('/leases').json()['id']
    assert client.post(f'/leases/{lease}/persona', json={**PERSONA_BODY, 'extra': 1}).status_code == 422
