"""Opt-in Assisted features: prompt proposals and automatic image evaluation.

Neither endpoint ever submits an image generation job; the user decides.
"""

import json
import re
from typing import Annotated, Any, Literal, get_args
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, model_validator

from backend.auth import auth_enabled, current_user, require_csrf
from backend.models import ModelId
from backend.services import autofix, video, evaluator, masker, model_profiles, prompt_worker, refiner
from PIL import Image
from starlette.concurrency import run_in_threadpool
from backend.services.gallery import get_source
from backend.services.gpu_manager import GPUBusyError

router = APIRouter(prefix="/api/assisted")
TextPrompt = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
DraftTag = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
WORKER_ERRORS: dict[int | str, dict[str, Any]] = {
    401: {"description": "Authentication required"},
    403: {"description": "Browser CSRF validation failed"},
    404: {"description": "Feature disabled, or resource not found"},
    409: {"description": "GPU or worker busy"},
    502: {"description": "Invalid upstream response"},
    503: {"description": "Worker unavailable"},
    504: {"description": "Upstream timeout"},
}


class PromptBrief(BaseModel):
    model_config = ConfigDict(extra="forbid")
    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    model: ModelId = "pony"
    # Safe defaults (rating_safe, "nsfw" negative). Off = nothing is added or filtered in either direction.
    safe: bool = True


class PersonaIdea(BaseModel):
    """A short idea for a character (Italian or English) and what kind of character it is."""
    model_config = ConfigDict(extra="forbid")
    idea: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=600)]
    kind: Literal["person", "character"]


class PersonaDraft(BaseModel):
    """The blocks of a persona written by the language model: a starting point, never saved by itself."""
    model_config = ConfigDict(strict=True, extra="forbid")
    name: str = Field(min_length=1, max_length=60)
    age: int | None = Field(ge=18, le=120)
    identity: str = Field(max_length=1500)
    body: str = Field(max_length=1000)
    outfit: str = Field(max_length=1000)
    avoid: str = Field(max_length=400)


# An idea about a minor is refused before it reaches the model: the app is for fictional adults and non-human characters.
# A word list cannot be exhaustive; the form and the prompt of the worker are the other two layers.
_MINOR_WORDS = re.compile(
    r"\b(child|children|kid|kids|minor|minors|underage|under[- ]age|under 18|teen|teens|teenager|teenagers|toddler|infant|"
    r"schoolgirl|schoolboy|loli|lolita|shota|preteen|pre-teen|juvenile|bambin\w*|ragazzin\w*|minorenn\w*|adolescent\w*|infanzia|"
    r"liceale|studentessa)\b", re.IGNORECASE)


class SuggestedParams(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    steps: int = Field(ge=1, le=100)
    cfg: float = Field(ge=1, le=20)
    sampler: Literal["euler", "euler_ancestral", "dpmpp_2m", "dpmpp_2m_sde", "dpmpp_sde"]
    scheduler: Literal["normal", "karras", "simple"]
    width: int = Field(ge=512, le=2048, multiple_of=8)
    height: int = Field(ge=512, le=2048, multiple_of=8)


class PromptDraft(BaseModel):
    """What the language model writes: the brief's facts in slots (see services/model_profiles.py)."""
    model_config = ConfigDict(strict=True, extra="forbid")
    female: int = Field(ge=0, le=12)
    male: int = Field(ge=0, le=12)
    subjects: list[DraftTag] = Field(max_length=4)
    details: list[DraftTag] = Field(max_length=12)
    action: list[DraftTag] = Field(max_length=4)
    setting: list[DraftTag] = Field(max_length=6)
    time_weather: list[DraftTag] = Field(max_length=3)
    framing: list[DraftTag] = Field(max_length=3)
    lighting: list[DraftTag] = Field(max_length=3)
    medium: str = Field(max_length=60)
    style: Literal["anime", "cartoon", "painterly", "realistic"]
    aspect: Literal["portrait", "landscape", "square"]
    avoid: list[DraftTag] = Field(max_length=5)
    alt_lighting: list[DraftTag] = Field(min_length=1, max_length=3)
    alt_framing: list[DraftTag] = Field(min_length=1, max_length=3)
    notes: str = Field(max_length=1000)


class PromptProposal(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    positive_prompt: TextPrompt
    negative_prompt: str = Field(max_length=4000)
    suggested_params: SuggestedParams
    variants: list[TextPrompt] = Field(min_length=2, max_length=2)
    notes: str = Field(max_length=1000)


Score = Annotated[int, Field(ge=1, le=10)]
Category = Literal["prompt_adherence", "composition", "lighting", "color", "detail", "artifacts", "coherence"]


class Scores(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    prompt_adherence: Score
    composition: Score
    lighting: Score
    color: Score
    detail: Score
    artifacts: Score
    coherence: Score


class Issue(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    category: Category
    severity: Literal["low", "medium", "high"]
    description: Annotated[str, StringConstraints(min_length=1, max_length=300)]


class EvaluationReport(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    scores: Scores
    overall: Score
    confidence: float = Field(ge=0, le=1)
    summary: Annotated[str, StringConstraints(min_length=1, max_length=600)]
    issues: list[Issue] = Field(max_length=8)


Observation = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class Observations(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    people: int = Field(ge=0, le=50)
    anomalies: list[Observation] = Field(max_length=8)
    mismatches: list[Observation] = Field(max_length=8)


class WorkerEvaluation(EvaluationReport):
    """Worker output: the report plus the observations it is calibrated against (never stored as-is)."""
    observations: Observations


class Evaluation(EvaluationReport):
    id: str
    job_id: str
    image: str
    model: str
    created: float


class EvaluationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    job_id: UUID
    image: str = Field(max_length=300)


class FeatureCapability(BaseModel):
    enabled: bool
    api_version: Literal[1] = 1
    maturity: Literal["preview"] = "preview"


class AssistedCapabilities(BaseModel):
    schema_version: Literal[1] = 1
    prompt_generator: FeatureCapability
    image_evaluator: FeatureCapability
    image_masker: FeatureCapability
    prompt_refiner: FeatureCapability
    # Optional automatic face pass after a generation (needs the Image Masker). Additive field; older clients ignore it.
    auto_fix: FeatureCapability | None = None
    # Image to video (needs the Wan 2.2 files on the GPU node). Additive; absent = not available.
    video: FeatureCapability | None = None


def prompt_feature_enabled() -> bool:
    return prompt_worker.enabled() and auth_enabled()


def evaluator_feature_enabled() -> bool:
    return prompt_worker.evaluator_enabled() and auth_enabled()


def refiner_feature_enabled() -> bool:
    return prompt_feature_enabled() and evaluator_feature_enabled()


def require_refiner_feature() -> None:
    if not refiner_feature_enabled():
        raise HTTPException(404, "Prompt refinement disabled")


def masker_feature_enabled() -> bool:
    return prompt_worker.masker_enabled() and auth_enabled()


def require_masker_feature() -> None:
    if not masker_feature_enabled():
        raise HTTPException(404, "Image Masker disabled")


def require_prompt_feature() -> None:
    if not prompt_feature_enabled():
        raise HTTPException(404, "Prompt Generator disabled")


def require_evaluator_feature() -> None:
    if not evaluator_feature_enabled():
        raise HTTPException(404, "Image Evaluator disabled")


@router.get("/capabilities", dependencies=[Depends(current_user)])
def assisted_capabilities(response: Response) -> AssistedCapabilities:
    """Report enabled configuration, not GPU health or queue availability."""
    response.headers["Cache-Control"] = "no-store"
    return AssistedCapabilities(
        prompt_generator=FeatureCapability(enabled=prompt_feature_enabled()),
        image_evaluator=FeatureCapability(enabled=evaluator_feature_enabled()),
        image_masker=FeatureCapability(enabled=masker_feature_enabled()),
        prompt_refiner=FeatureCapability(enabled=refiner_feature_enabled()),
        auto_fix=FeatureCapability(enabled=masker_feature_enabled() and autofix.enabled()),
        video=FeatureCapability(enabled=video.enabled() and auth_enabled()),
    )


class AssistedStatus(BaseModel):
    model_config = ConfigDict(extra="forbid")
    phase: Literal["idle", "waiting", "freeing", "loading", "running", "working"]
    operation: Literal["propose", "evaluate", "refine", "persona", "segment"] | None
    elapsed_seconds: float | None


@router.get("/status", dependencies=[Depends(current_user)])
async def assisted_status(response: Response) -> AssistedStatus:
    """What the AI worker is doing right now, to explain a slow request (GPU freeing, model loading)."""
    response.headers["Cache-Control"] = "no-store"
    async with httpx.AsyncClient(base_url=prompt_worker.WORKER_URL, trust_env=False) as worker:
        return AssistedStatus.model_validate(await prompt_worker.status(worker))


async def _call_worker(call, payload: dict, model: type[BaseModel]) -> BaseModel:
    """One leased worker call; transport failures and invalid output map to stable API errors."""
    try:
        async with (
            httpx.AsyncClient(base_url=prompt_worker.WORKER_URL, trust_env=False) as worker,
            httpx.AsyncClient(trust_env=False) as renderer,
        ):
            result = await call(worker, renderer, payload)
        return model.model_validate(result)
    except GPUBusyError:
        raise HTTPException(409, "GPU busy; try again when the queue is idle") from None
    except httpx.TimeoutException:
        raise HTTPException(504, "AI worker timed out") from None
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 409 and exc.request.url.host == "127.0.0.1" and exc.request.url.port == 18189:
            raise HTTPException(409, "AI worker busy") from None
        if exc.response.status_code == 502:
            raise HTTPException(502, "AI worker returned an invalid response") from None
        raise HTTPException(503, "AI worker unavailable") from None
    except httpx.RequestError:
        raise HTTPException(503, "AI worker unavailable") from None
    except (ValidationError, ValueError, KeyError, TypeError):
        raise HTTPException(502, "AI worker returned an invalid response") from None


@router.post(
    "/prompts", response_model=PromptProposal,
    dependencies=[Depends(require_prompt_feature), Depends(require_csrf), Depends(current_user)],
    responses=WORKER_ERRORS,
)
async def propose_prompt(brief: PromptBrief, response: Response) -> BaseModel:
    draft = await _call_worker(prompt_worker.propose, brief.model_dump(), PromptDraft)
    try:
        proposal = PromptProposal.model_validate(
            model_profiles.compose(brief.model, draft.model_dump(), brief=brief.description, safe=brief.safe))
    except (ValidationError, ValueError):
        raise HTTPException(502, "AI worker returned an invalid response") from None
    response.headers["Cache-Control"] = "no-store"
    return proposal


@router.post(
    "/persona-drafts", response_model=PersonaDraft,
    dependencies=[Depends(require_prompt_feature), Depends(require_csrf), Depends(current_user)],
    responses={**WORKER_ERRORS, 422: {"description": "The idea describes a minor"}},
)
async def draft_persona(body: PersonaIdea, response: Response) -> BaseModel:
    """Blocks (name, age, identity, body, outfit, avoid) for a persona from a short idea. Nothing is saved."""
    if _MINOR_WORDS.search(body.idea):
        raise HTTPException(422, "Only adult people and non-human characters are supported")
    draft = await _call_worker(prompt_worker.persona_draft, body.model_dump(), PersonaDraft)
    if (body.kind == "person") != (draft.age is not None):
        raise HTTPException(502, "AI worker returned an invalid response")
    response.headers["Cache-Control"] = "no-store"
    return draft


@router.post(
    "/evaluations", response_model=Evaluation,
    dependencies=[Depends(require_evaluator_feature), Depends(require_csrf)],
    responses=WORKER_ERRORS,
)
async def evaluate_image(body: EvaluationRequest, response: Response, user: dict = Depends(current_user)) -> dict:
    row, path = get_source(body.job_id, body.image, user["id"])  # 404 unless the caller owns it
    settings = json.loads(row["settings"])
    payload = {"image_b64": evaluator.prepare_image(path), "prompt": settings.get("prompt", ""),
               "negative": settings.get("negative", "")}
    raw = await _call_worker(prompt_worker.evaluate, payload, WorkerEvaluation)
    report = EvaluationReport.model_validate(evaluator.calibrate(raw.model_dump(), payload["prompt"]))
    response.headers["Cache-Control"] = "no-store"
    return evaluator.save(str(body.job_id), body.image, user["id"], report.model_dump())


class WorkerRefinement(BaseModel):
    """What the language model proposes: tag edits, never a rewritten prompt."""
    model_config = ConfigDict(strict=True, extra="forbid")
    remove: list[DraftTag] = Field(max_length=2)  # removing the user's own tags is the exception
    add_positive: list[DraftTag] = Field(max_length=6)
    add_negative: list[DraftTag] = Field(max_length=6)
    notes: str = Field(max_length=600)

    @model_validator(mode="after")
    def has_an_edit(self):
        if not (self.remove or self.add_positive or self.add_negative):
            raise ValueError("no edits proposed")
        return self


class PromptRefinement(BaseModel):
    evaluation_id: str
    positive_prompt: str
    negative_prompt: str
    removed: list[str]
    added_positive: list[str]
    added_negative: list[str]
    notes: str


_SEVERITY = {"high": 0, "medium": 1, "low": 2}


@router.post(
    "/prompt-refinements", response_model=PromptRefinement,
    dependencies=[Depends(require_refiner_feature), Depends(require_csrf)],
    responses=WORKER_ERRORS,
)
async def refine_prompt(body: EvaluationRequest, response: Response, user: dict = Depends(current_user)) -> dict:
    """Preview of prompt fixes for the problems an evaluation found. Never queues a generation."""
    row, _path = get_source(body.job_id, body.image, user["id"])
    reports = [e for e in evaluator.for_job(str(body.job_id), user["id"]) if e["image"] == body.image]
    if not reports:
        raise HTTPException(409, "Evaluate this image first")
    report = max(reports, key=lambda e: e["created"])
    if not report["issues"]:
        raise HTTPException(422, "The evaluation found no issues to fix")
    settings = json.loads(row["settings"])
    issues = sorted(report["issues"], key=lambda i: _SEVERITY[i["severity"]])
    payload = {
        "prompt": settings.get("prompt", ""), "negative": settings.get("negative", ""),
        "model": settings.get("model", "pony") if settings.get("model") in get_args(ModelId) else "pony",
        "findings": [f"{i['severity']} {i['category']}: {i['description']}" for i in issues[:11]] + [report["summary"]],
    }
    edits = await _call_worker(prompt_worker.refine, payload, WorkerRefinement)
    result = refiner.apply_edits(payload["prompt"], payload["negative"], edits.model_dump())
    if not (result["removed"] or result["added_positive"] or result["added_negative"]):
        raise HTTPException(422, "No applicable prompt changes were found")
    response.headers["Cache-Control"] = "no-store"
    return {"evaluation_id": report["id"], "notes": edits.notes, **result}


class MaskRequest(EvaluationRequest):
    concept: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class WorkerMask(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    mask_png: str | None = Field(max_length=masker.MAX_MASK_BASE64)
    score: float | None = Field(ge=0, le=1)


class MaskProposal(BaseModel):
    mask_png: str | None
    score: float | None
    model: Literal["SAM 3"] = "SAM 3"
    width: int
    height: int


@router.post("/masks", dependencies=[Depends(require_masker_feature), Depends(require_csrf)], responses=WORKER_ERRORS)
async def propose_mask(body: MaskRequest, response: Response, user: dict = Depends(current_user)) -> MaskProposal:
    _, path = get_source(body.job_id, body.image, user["id"])
    try:
        image_b64, input_size, native_size = await run_in_threadpool(masker.prepare, path)
    except FileNotFoundError:
        raise HTTPException(404, "Image not found") from None
    except (ValueError, OSError, Image.DecompressionBombError):
        raise HTTPException(422, "Unsupported Image Masker source") from None
    raw = await _call_worker(prompt_worker.segment, {"image_b64": image_b64, "concept": body.concept}, WorkerMask)
    result = WorkerMask.model_validate(raw)
    if (result.mask_png is None) != (result.score is None):
        raise HTTPException(502, "AI worker returned an invalid response")
    encoded = None
    if result.mask_png is not None:
        try:
            encoded = await run_in_threadpool(masker.native_mask, result.mask_png, input_size, native_size)
        except ValueError:
            raise HTTPException(502, "AI worker returned an invalid mask") from None
    get_source(body.job_id, body.image, user["id"])
    response.headers["Cache-Control"] = "no-store"
    return MaskProposal(mask_png=encoded, score=result.score, width=native_size[0], height=native_size[1])


@router.get("/evaluations", response_model=list[Evaluation], dependencies=[Depends(require_evaluator_feature)])
def list_evaluations(job_id: UUID, response: Response, user: dict = Depends(current_user)) -> list[dict]:
    response.headers["Cache-Control"] = "no-store"
    return evaluator.for_job(str(job_id), user["id"])
