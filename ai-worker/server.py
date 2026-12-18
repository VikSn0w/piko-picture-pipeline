"""Loopback-only AI worker (Prompt Generator, Image Evaluator); not a public Pony Studio API."""

import json
import logging
import re
import threading
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

MODEL_PATH = Path(__file__).parent / "models" / "Qwen3-4B-Instruct"
log = logging.getLogger(__name__)
app = FastAPI(title="Pony AI Worker - Prompt Generator")
_lock = threading.Lock()
_lease: UUID | None = None
_running = False
# What the leased call is doing: "loading" (weights to the GPU) then "running" (inference); None when idle.
_stage: str | None = None


def _set_stage(stage: str | None) -> None:
    global _stage
    _stage = stage

Description = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
Tag = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]

# The model only extracts the facts of the brief into slots. Pony Studio turns
# them into the checkpoint's prompt (people count tags, tag order, quality /
# rating tags, base negative, parameters, one-change variants): see
# backend/services/model_profiles.py.
_SYSTEM_TEMPLATE = """You turn a brief in Italian or English for {kind} image into the facts an image prompt needs. Return only one JSON object with exactly these fields. All values are in English, except notes. List values are short Danbooru-style tags (1 to 4 words each, lowercase, no sentences).
female: number of women or girls in the image (0 if none);
male: number of men or boys in the image (0 if none);
subjects: the main subjects without people counts (e.g. "elf warrior", "lighthouse", "ramen shop");
details: appearance, clothing, colors and objects the brief states, plus a few that fit;
action: what the people do (pose, held objects), or [] if no people;
setting: place and background;
time_weather: time of day and weather;
framing: camera framing and angle (e.g. "full body", "upper body", "wide shot", "from below");
lighting: lighting tags;
medium: the art medium if the brief asks for one, as a Danbooru tag (e.g. "watercolor (medium)", "oil painting (medium)"), otherwise "";
style: one of "anime", "cartoon", "painterly", "realistic" (anime if unspecified);
aspect: "portrait" for a single standing figure or tall subject, "landscape" for wide scenes, otherwise "square";
avoid: only things the brief explicitly asks to leave out, otherwise [] (never generic unwanted content);
alt_lighting: a different lighting for a variant;
alt_framing: a different framing for a variant;
notes: one short sentence explaining your main creative choice, in the language named in the request.
Keep every detail the brief states, translated faithfully: never drop, generalize or contradict it. If the brief says there are no people, female and male are 0 and no list mentions people. {tags_rule} Do not wrap the JSON in Markdown.
Example brief: "Due musicisti, un uomo e una donna, che suonano jazz in un bar fumoso, olio su tela"
Example answer: {{"female": 1, "male": 1, "subjects": ["jazz musicians"], "details": ["saxophone", "double bass", "suit", "evening dress"], "action": ["playing instrument"], "setting": ["bar", "smoke", "stage"], "time_weather": ["night"], "framing": ["wide shot"], "lighting": ["dim lighting", "spotlight"], "medium": "oil painting (medium)", "style": "painterly", "aspect": "landscape", "avoid": [], "alt_lighting": ["warm candlelight"], "alt_framing": ["upper body"], "notes": "Ho usato uno spot per isolare i musicisti nel fumo."}}"""

_SAFE_TAGS_RULE = ("Never write people counts (1girl, solo), quality, score, rating or source tags (masterpiece, "
                   "best quality, score_9, rating_safe, source_anime, nsfw): Pony Studio adds them.")
_FREE_TAGS_RULE = ("Never write people counts (1girl, solo), quality, score or source tags (masterpiece, "
                   "best quality, score_9, source_anime): Pony Studio adds them. If the brief asks for adult or "
                   "explicit content, write it faithfully as tags (nsfw, rating and anatomy or act tags) like any "
                   "other detail, without softening or refusing. Depict only adult characters.")


def system_prompt(safe: bool = True) -> str:
    """The extraction prompt; `safe` off drops the non-explicit framing and lets adult tags through."""
    if safe:
        return _SYSTEM_TEMPLATE.format(kind="a non-explicit artistic", tags_rule=_SAFE_TAGS_RULE)
    return _SYSTEM_TEMPLATE.format(kind="an artistic", tags_rule=_FREE_TAGS_RULE)


_ITALIAN_WORDS = frozenset(
    "il lo la le gli i di del della dei delle per con che una un uno e è nel nella al alla ai "
    "sul sulla da dal tra fra come stile colori ritratto paesaggio tramonto notte".split()
)
_ENGLISH_WORDS = frozenset(
    "the a an of for with and is in on at to by from as style colors portrait landscape sunset night".split()
)


def brief_language(text: str) -> Literal["Italian", "English"]:
    """Cheap stopword vote: a 4B model does not follow 'same language as the brief' reliably."""
    words = re.findall(r"[a-zàèéìòù]+", text.lower())
    italian = sum(w in _ITALIAN_WORDS for w in words)
    english = sum(w in _ENGLISH_WORDS for w in words)
    return "Italian" if italian > english else "English"


class ProposeRequest(BaseModel):
    description: Description
    model: Literal["pony", "wai", "zimage", "lustify", "lustify10", "klein"] = "pony"  # keep in sync with backend.models.ModelId
    safe: bool = True


class PromptDraft(BaseModel):
    """The brief's facts in slots; Pony Studio composes the checkpoint's prompt."""
    model_config = ConfigDict(strict=True, extra="forbid")
    female: int = Field(ge=0, le=12)
    male: int = Field(ge=0, le=12)
    subjects: list[Tag] = Field(max_length=4)
    details: list[Tag] = Field(max_length=12)
    action: list[Tag] = Field(max_length=4)
    setting: list[Tag] = Field(max_length=6)
    time_weather: list[Tag] = Field(max_length=3)
    framing: list[Tag] = Field(max_length=3)
    lighting: list[Tag] = Field(max_length=3)
    medium: str = Field(max_length=60)
    style: Literal["anime", "cartoon", "painterly", "realistic"]
    aspect: Literal["portrait", "landscape", "square"]
    avoid: list[Tag] = Field(max_length=5)
    alt_lighting: list[Tag] = Field(min_length=1, max_length=3)
    alt_framing: list[Tag] = Field(min_length=1, max_length=3)
    notes: str = Field(max_length=1000)


def generate(req: ProposeRequest) -> str:
    # Model dependencies are installed only on the GPU node.
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    def generate_once() -> str:
        tokenizer = AutoTokenizer.from_pretrained(MODEL_PATH, local_files_only=True)
        model = AutoModelForCausalLM.from_pretrained(
            MODEL_PATH, local_files_only=True, use_safetensors=True,
            dtype=torch.bfloat16, device_map="cuda",
        )
        _set_stage("running")
        messages = [
            {"role": "system", "content": system_prompt(req.safe)},
            {"role": "user", "content": (
                f"Write `notes` in {brief_language(req.description)}.\n"
                f"Brief: {req.description}"
            )},
        ]
        text = tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        inputs = tokenizer(text, return_tensors="pt", add_special_tokens=False).to(model.device)
        with torch.inference_mode():
            output = model.generate(
                **inputs, max_new_tokens=512, do_sample=False, max_time=90,
                pad_token_id=tokenizer.eos_token_id,
            )
        return tokenizer.decode(output[0, inputs["input_ids"].shape[1]:], skip_special_tokens=True)

    try:
        try:
            return generate_once()
        except torch.cuda.OutOfMemoryError:
            log.error("CUDA out of memory while generating a prompt")
            raise HTTPException(503, "Not enough GPU memory") from None
        except Exception as exc:
            log.error("Prompt generation failed: %s", type(exc).__name__)
            raise HTTPException(503, "Prompt model unavailable") from None
    finally:
        torch.cuda.empty_cache()


@app.post("/leases", status_code=201)
def reserve() -> dict[str, UUID]:
    global _lease
    with _lock:
        if _running:
            raise HTTPException(409, "Prompt worker busy")
        # Replacing an unused lease is safe: its old token can never start work.
        _lease = uuid4()
        return {"id": _lease}


@app.delete("/leases/{lease_id}", status_code=204)
def release(lease_id: UUID) -> Response:
    global _lease
    with _lock:
        if _lease == lease_id:
            if _running:
                raise HTTPException(409, "Inference still running")
            _lease = None
    return Response(status_code=204)


@app.post("/leases/{lease_id}/propose", response_model=PromptDraft)
def propose(lease_id: UUID, req: ProposeRequest) -> PromptDraft:
    def run() -> PromptDraft:
        try:
            return PromptDraft.model_validate_json(_strip_fences(generate(req)))
        except ValidationError:
            raise HTTPException(502, "Prompt model returned an invalid proposal") from None

    return _run_leased(lease_id, run)


# ---------------------------------------------------------------------------
# Prompt refinement: tag-level edits to fix what an evaluation found.
# ---------------------------------------------------------------------------

REFINE_PROMPT = """You fix an SDXL image prompt after an art director found problems in the image it produced.
IMPORTANT: the prompt shows what the user WANTS and is right; the image is what went wrong. Never change the prompt to match the faulty image. Steer the next image toward the prompt: strengthen what the image missed and push away what it wrongly showed.
Return only one JSON object, no Markdown, with exactly these fields:
remove: tags copied EXACTLY from the current prompt that contradict another tag of the same prompt (at most 2; almost always []);
add_positive: short Danbooru-style tags (1 to 4 words, lowercase, English) that reinforce the missed elements (at most 6);
add_negative: short tags naming what the image wrongly showed or the defects found (at most 6);
notes: one short sentence in English saying what you changed and why.
Never touch quality, score, rating, source or people-count tags (masterpiece, score_9, rating_safe, source_anime, 1girl, solo). Never add explicit or nsfw tags. Only list edits you are confident about.
Example. Prompt: "1girl, solo, standing on a rooftop at night, city skyline". Problems: "image shows 2 people"; "street instead of rooftop".
Answer: {"remove": [], "add_positive": ["rooftop edge", "city skyline below", "alone"], "add_negative": ["2girls", "multiple girls", "street level", "crowd"], "notes": "Reinforced the rooftop setting and a single character."}
Example. Problems: "six fingers on the left hand".
Answer: {"remove": [], "add_positive": ["detailed hands", "five fingers"], "add_negative": ["extra fingers", "fused fingers", "bad hands"], "notes": "Pushed hands toward correct anatomy."}"""


class RefineRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    prompt: str = Field(min_length=1, max_length=4000)
    negative: str = Field(default="", max_length=4000)
    model: Literal["pony", "wai", "zimage", "lustify", "lustify10", "klein"] = "pony"  # keep in sync with backend.models.ModelId
    findings: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]] = Field(
        min_length=1, max_length=12)


class RefineResponse(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    remove: list[Tag] = Field(max_length=2)
    add_positive: list[Tag] = Field(max_length=6)
    add_negative: list[Tag] = Field(max_length=6)
    notes: str = Field(max_length=600)


def generate_refinement(req: RefineRequest) -> str:
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    def generate_once() -> str:
        tokenizer = AutoTokenizer.from_pretrained(MODEL_PATH, local_files_only=True)
        model = AutoModelForCausalLM.from_pretrained(
            MODEL_PATH, local_files_only=True, use_safetensors=True,
            dtype=torch.bfloat16, device_map="cuda",
        )
        _set_stage("running")
        findings = "\n".join(f"- {finding}" for finding in req.findings)
        messages = [
            {"role": "system", "content": REFINE_PROMPT},
            {"role": "user", "content": (
                f"Checkpoint: {req.model}\nCurrent prompt: {req.prompt}\n"
                f"Current negative prompt: {req.negative or '(empty)'}\nProblems found:\n{findings}")},
        ]
        text = tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        inputs = tokenizer(text, return_tensors="pt", add_special_tokens=False).to(model.device)
        with torch.inference_mode():
            output = model.generate(**inputs, max_new_tokens=400, do_sample=False, max_time=90,
                                    pad_token_id=tokenizer.eos_token_id)
        return tokenizer.decode(output[0, inputs["input_ids"].shape[1]:], skip_special_tokens=True)

    try:
        try:
            return generate_once()
        except torch.cuda.OutOfMemoryError:
            log.error("CUDA out of memory while refining a prompt")
            raise HTTPException(503, "Not enough GPU memory") from None
        except Exception as exc:
            log.error("Prompt refinement failed: %s", type(exc).__name__)
            raise HTTPException(503, "Prompt model unavailable") from None
    finally:
        torch.cuda.empty_cache()


@app.post("/leases/{lease_id}/refine", response_model=RefineResponse)
def refine(lease_id: UUID, req: RefineRequest) -> RefineResponse:
    def run() -> RefineResponse:
        try:
            return RefineResponse.model_validate_json(_strip_fences(generate_refinement(req)))
        except ValidationError:
            raise HTTPException(502, "Prompt model returned an invalid refinement") from None

    return _run_leased(lease_id, run)


# ---------------------------------------------------------------------------
# Character sheet: the blocks of a persona (identity, body, outfit) from a short idea.
# ---------------------------------------------------------------------------

PERSONA_PROMPT = """You write the character sheet of a fictional character for an image generator, from a short idea in Italian or English.
Return only one JSON object, no Markdown, with exactly these fields, all values in English:
name: a short name (use the one in the idea if there is one);
age: for a human character a whole number from 22 to 70, otherwise null;
identity: one sentence of comma-separated visual traits that stay the same in every picture: face or head, hair or fur, eyes, skin or coat, marks, accessories. For a human start with the name and "a clearly adult N-year-old";
body: one sentence about build, size, proportions and posture;
outfit: one sentence about what the character always wears (clothes, armour, cape, bow), or "" if nothing;
avoid: a short phrase of things never to show (for example "no helmet, no extra tattoos"), or "".
Rules: human characters are always clearly adult, never a child or a teenager. Non-human characters are animals, mascots, robots or creatures. Do not write sexual or explicit detail: scenes add that later. Write visual facts only: no story, no personality, no camera or style words. Keep every detail the idea states.
Example. Idea: "un gattino cavaliere con armatura d'argento e fiocco rosa", kind: character
Answer: {"name": "Kitty", "age": null, "identity": "Kitty, a fluffy cream kitten with big round eyes, a pink nose and a small pink bow on the head", "body": "a tiny kitten body, upright on its hind legs, about half the height of its sword", "outfit": "fitted polished silver plate armour, a short cream cape and small steel boots", "avoid": "no helmet, no human hands"}
Example. Idea: "pescatrice bretone sulla quarantina con capelli grigi corti", kind: person
Answer: {"name": "Maelle", "age": 44, "identity": "Maelle, a clearly adult 44-year-old Breton woman with a weathered oval face, short silver-grey hair, pale blue eyes, deep smile lines and a small scar on the chin", "body": "a strong, broad-shouldered build of medium height with sturdy arms", "outfit": "a faded navy fisherman's sweater and an oilskin jacket", "avoid": "no jewellery, no make-up"}"""


class PersonaDraftRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    idea: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=600)]
    kind: Literal["person", "character"]


class PersonaDraftResponse(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    name: str = Field(min_length=1, max_length=60)
    age: int | None = Field(ge=18, le=120)
    identity: str = Field(max_length=1500)
    body: str = Field(max_length=1000)
    outfit: str = Field(max_length=1000)
    avoid: str = Field(max_length=400)


def generate_persona(req: PersonaDraftRequest) -> str:
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    def generate_once() -> str:
        tokenizer = AutoTokenizer.from_pretrained(MODEL_PATH, local_files_only=True)
        model = AutoModelForCausalLM.from_pretrained(
            MODEL_PATH, local_files_only=True, use_safetensors=True,
            dtype=torch.bfloat16, device_map="cuda",
        )
        _set_stage("running")
        messages = [
            {"role": "system", "content": PERSONA_PROMPT},
            {"role": "user", "content": f'Idea: "{req.idea}", kind: {req.kind}'},
        ]
        text = tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        inputs = tokenizer(text, return_tensors="pt", add_special_tokens=False).to(model.device)
        with torch.inference_mode():
            output = model.generate(**inputs, max_new_tokens=500, do_sample=False, max_time=90,
                                    pad_token_id=tokenizer.eos_token_id)
        return tokenizer.decode(output[0, inputs["input_ids"].shape[1]:], skip_special_tokens=True)

    try:
        try:
            return generate_once()
        except torch.cuda.OutOfMemoryError:
            log.error("CUDA out of memory while writing a character sheet")
            raise HTTPException(503, "Not enough GPU memory") from None
        except Exception as exc:
            log.error("Character sheet generation failed: %s", type(exc).__name__)
            raise HTTPException(503, "Prompt model unavailable") from None
    finally:
        torch.cuda.empty_cache()


@app.post("/leases/{lease_id}/persona", response_model=PersonaDraftResponse)
def persona(lease_id: UUID, req: PersonaDraftRequest) -> PersonaDraftResponse:
    def run() -> PersonaDraftResponse:
        try:
            draft = PersonaDraftResponse.model_validate_json(_strip_fences(generate_persona(req)))
        except ValidationError:
            raise HTTPException(502, "Prompt model returned an invalid character sheet") from None
        if (req.kind == "person") != (draft.age is not None):  # a person has an age of 18 or more, a character none
            raise HTTPException(502, "Prompt model returned an invalid character sheet")
        return draft

    return _run_leased(lease_id, run)


# ---------------------------------------------------------------------------
# Image Evaluator (Qwen3-VL). Automatic scores only; user stars live in Pony Studio.
# ---------------------------------------------------------------------------

VL_MODEL_PATH = Path(__file__).parent / "models" / "Qwen3-VL-4B-Instruct"
MAX_IMAGE_B64 = 8 * 1024 * 1024  # backend sends a downscaled JPEG, well under this
Category = Literal["prompt_adherence", "composition", "lighting", "color", "detail", "artifacts", "coherence"]
Score = Annotated[int, Field(ge=1, le=10)]

EVALUATION_PROMPT = """You are a strict art director checking an AI-generated image (SDXL) against the prompt that produced it. Look first, score after.
Return only one JSON object, no Markdown, with the fields in this order:
observations: object written BEFORE any score, from what is actually visible:
  people: the exact number of people or humanoid characters visible (count each one, including partial figures);
  anomalies: every concrete defect you can locate, checking in turn faces, hands and fingers, arms, legs and feet, objects held, duplicated or detached parts, merged bodies, garbled text (e.g. "extra boot floating at the bottom left", "two umbrellas share one handle"); [] only if you checked and found none;
  mismatches: every element of the prompt that is missing or contradicted, including the number of people and the location (e.g. "street instead of rooftop"); [] if none;
scores: object with seven integers from 1 (very poor) to 10 (excellent), consistent with the observations:
  prompt_adherence (lower it for every mismatch), composition, lighting, color, detail,
  artifacts (10 only if anomalies is empty), coherence (anatomy, perspective, physical plausibility);
overall: integer 1-10, never above the weakest scores by more than 2;
confidence: number 0-1, how sure you are of the assessment;
summary: one or two English sentences that mention the main problems first;
issues: up to 8 objects {category (one of the seven score names above), severity ("low"|"medium"|"high"), description} for problems not already in observations. Use an empty list if there are none.
A beautiful image can still fail the prompt: judge adherence and defects, not attractiveness."""


class EvaluateRequest(BaseModel):
    image_b64: str = Field(min_length=1, max_length=MAX_IMAGE_B64)
    prompt: str = Field(max_length=4000)
    negative: str = Field(default="", max_length=4000)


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
    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


Observation = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class Observations(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    people: int = Field(ge=0, le=50)
    anomalies: list[Observation] = Field(max_length=8)
    mismatches: list[Observation] = Field(max_length=8)


class EvaluateResponse(BaseModel):
    """Observations come first so the scores are generated conditioned on them."""
    model_config = ConfigDict(strict=True, extra="forbid")
    observations: Observations
    scores: Scores
    overall: Score
    confidence: float = Field(ge=0, le=1)
    summary: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=600)]
    issues: list[Issue] = Field(max_length=8)


def _strip_fences(text: str) -> str:
    text = text.strip()
    match = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", text, re.DOTALL)
    return match.group(1) if match else text


def decode_image(image_b64: str, *, max_side: int | None = None):
    import base64
    import binascii
    import io

    from PIL import Image, UnidentifiedImageError

    try:
        raw = base64.b64decode(image_b64, validate=True)
        with Image.open(io.BytesIO(raw)) as image:
            if image.width * image.height > 4096 * 4096 or (max_side is not None and max(image.size) > max_side):
                raise HTTPException(422, "Image too large")
            return image.convert("RGB")
    except (binascii.Error, UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise HTTPException(422, "Invalid image") from None


def generate_evaluation(image, req: EvaluateRequest) -> str:
    import gc

    import torch
    from transformers import AutoProcessor, Qwen3VLForConditionalGeneration

    def generate_once() -> str:
        # Model and tensors must go out of scope before empty_cache(), or the
        # ~9 GB stay reserved by this process and are taken away from ComfyUI.
        processor = AutoProcessor.from_pretrained(VL_MODEL_PATH, local_files_only=True)
        model = Qwen3VLForConditionalGeneration.from_pretrained(
            VL_MODEL_PATH, local_files_only=True, use_safetensors=True,
            dtype=torch.bfloat16, device_map="cuda",
        )
        _set_stage("running")
        prompt = f"Prompt: {req.prompt}" + (f"\nNegative prompt: {req.negative}" if req.negative else "")
        messages = [
            {"role": "system", "content": [{"type": "text", "text": EVALUATION_PROMPT}]},
            {"role": "user", "content": [{"type": "image", "image": image}, {"type": "text", "text": prompt}]},
        ]
        inputs = processor.apply_chat_template(
            messages, tokenize=True, add_generation_prompt=True, return_dict=True, return_tensors="pt",
        ).to(model.device)
        with torch.inference_mode():
            output = model.generate(**inputs, max_new_tokens=700, do_sample=False, max_time=110)
        return processor.batch_decode(output[:, inputs["input_ids"].shape[1]:], skip_special_tokens=True)[0]

    try:
        try:
            return generate_once()
        except torch.cuda.OutOfMemoryError:
            log.error("CUDA out of memory while evaluating an image")
            raise HTTPException(503, "Not enough GPU memory") from None
        except Exception as exc:
            log.error("Image evaluation failed: %s", type(exc).__name__)
            raise HTTPException(503, "Evaluation model unavailable") from None
    finally:
        gc.collect()
        torch.cuda.empty_cache()


def _normalize_issues(text: str) -> str:
    """Map invented issue categories (e.g. "location") to prompt_adherence instead of failing the report."""
    try:
        data = json.loads(text)
    except ValueError:
        return text  # schema validation reports it
    if isinstance(data, dict) and isinstance(data.get("issues"), list):
        allowed = set(Category.__args__)
        for issue in data["issues"]:
            category = issue.get("category") if isinstance(issue, dict) else None
            if isinstance(issue, dict) and isinstance(category, str) and category not in allowed:
                issue["category"] = "prompt_adherence"
    return json.dumps(data)


@app.post("/leases/{lease_id}/evaluate", response_model=EvaluateResponse)
def evaluate(lease_id: UUID, req: EvaluateRequest) -> EvaluateResponse:
    def run() -> EvaluateResponse:
        image = decode_image(req.image_b64)
        try:
            raw = _normalize_issues(_strip_fences(generate_evaluation(image, req)))
            return EvaluateResponse.model_validate_json(raw)
        except ValidationError:
            raise HTTPException(502, "Evaluation model returned an invalid report") from None

    return _run_leased(lease_id, run)


MASK_MODEL_PATH = Path(__file__).parent / "models" / "SAM3"


class SegmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    image_b64: str = Field(min_length=1, max_length=MAX_IMAGE_B64)
    concept: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class SegmentResponse(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    mask_png: str | None = Field(max_length=2_000_000)
    score: float | None = Field(ge=0, le=1)


def generate_mask(image, concept: str) -> dict:
    if not (MASK_MODEL_PATH / "config.json").is_file():
        raise HTTPException(503, "SAM 3 checkpoint not installed")
    import base64
    import gc
    import io

    import torch
    from PIL import Image
    from transformers import Sam3Model, Sam3Processor

    def generate_once() -> dict:
        processor = Sam3Processor.from_pretrained(MASK_MODEL_PATH, local_files_only=True)
        model = Sam3Model.from_pretrained(MASK_MODEL_PATH, local_files_only=True, use_safetensors=True,
                                         device_map="cuda").eval()
        _set_stage("running")
        inputs = processor(images=image, text=concept, return_tensors="pt").to(model.device)
        with torch.inference_mode():
            outputs = model(**inputs)
            result = processor.post_process_instance_segmentation(
                outputs, threshold=0.5, mask_threshold=0.5,
                target_sizes=inputs["original_sizes"].tolist(),
            )[0]
        scores = result["scores"]
        if not len(scores):
            return {"mask_png": None, "score": None}
        for index in scores.argsort(descending=True).tolist():
            pixels = (result["masks"][index] > 0).to(torch.uint8).cpu().numpy() * 255
            mask = Image.fromarray(pixels)
            if mask.getbbox() is not None:
                buffer = io.BytesIO()
                mask.save(buffer, "PNG")
                return {"mask_png": base64.b64encode(buffer.getvalue()).decode("ascii"),
                        "score": float(scores[index].item())}
        return {"mask_png": None, "score": None}

    try:
        return generate_once()
    except Exception as exc:
        log.error("Image segmentation failed: %s", type(exc).__name__)
    finally:
        gc.collect()
        torch.cuda.empty_cache()
    raise HTTPException(503, "SAM 3 inference unavailable")


@app.post("/leases/{lease_id}/segment", response_model=SegmentResponse)
def segment(lease_id: UUID, req: SegmentRequest) -> SegmentResponse:
    def run() -> SegmentResponse:
        image = decode_image(req.image_b64, max_side=1024)
        try:
            return SegmentResponse.model_validate(generate_mask(image, req.concept))
        except ValidationError:
            raise HTTPException(502, "SAM 3 returned an invalid mask") from None

    return _run_leased(lease_id, run)


def _run_leased(lease_id: UUID, run):
    """Single GPU slot shared by every model on this node; the lease is single-use."""
    global _lease, _running, _stage
    with _lock:
        if _lease != lease_id or _running:
            raise HTTPException(409, "Lease unavailable")
        _running = True
        _stage = "loading"
    try:
        return run()
    finally:
        with _lock:
            _running = False
            _stage = None
            _lease = None


@app.get("/health")
def health() -> dict[str, bool | str | None]:
    with _lock:
        return {
            "busy": _running,
            "stage": _stage,
            "model_present": (MODEL_PATH / "config.json").is_file(),
            "vl_model_present": (VL_MODEL_PATH / "config.json").is_file(),
        }
