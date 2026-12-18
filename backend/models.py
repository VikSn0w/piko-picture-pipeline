"""Pydantic request models for the generation API."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


# Checkpoints: keep in sync with config.MODELS and model_profiles.PROFILES (a test enforces it).
ModelId = Literal["pony", "wai", "zimage", "lustify", "lustify10", "klein"]


MAX_LORAS = 4


class LoraUse(BaseModel):
    """One LoRA from ComfyUI's loras folder (GET /api/loras), applied to the model and the text encoder."""
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=200, pattern=r"^[\w][\w .()+\-]*\.safetensors$")
    weight: float = Field(default=1.0, ge=-2, le=2)


class Hires(BaseModel):
    """Second pass: upscale the latent, then denoise it again with the same sampler settings."""
    model_config = ConfigDict(extra="forbid")
    scale: float = Field(default=1.5, ge=1.25, le=2.0)
    denoise: float = Field(default=0.4, ge=0.2, le=0.7)


class Generation(BaseModel):
    model: ModelId = "pony"
    prompt: str = Field(min_length=1, max_length=4000)
    negative: str = Field(default="", max_length=4000)
    width: int = Field(default=1024, ge=512, le=2048, multiple_of=8)
    height: int = Field(default=1024, ge=512, le=2048, multiple_of=8)
    steps: int = Field(default=25, ge=1, le=100)
    cfg: float = Field(default=6, ge=1, le=20)
    seed: int | None = Field(default=None, ge=0, le=2147483647)
    batch: int = Field(default=1, ge=1, le=4)

    sampler: Literal[
        "euler", "euler_ancestral",
        "dpmpp_2m", "dpmpp_2m_sde",
        "dpmpp_sde", "res_multistep"
    ] = "euler"

    scheduler: Literal[
        "normal", "karras", "simple", "sgm_uniform"
    ] = "normal"

    clip_skip: Literal[1, 2] | None = None  # None: the model's own default (config.CLIP_SKIP_DEFAULT)
    loras: list[LoraUse] = Field(default_factory=list, max_length=MAX_LORAS)
    hires: Hires | None = None
    # A stored reference image (POST /api/references) of the person to keep: the model sees it as an edit
    # reference ("The same woman, now in a kitchen..."). Klein only; the reference must be the caller's own.
    character: UUID | None = None
    # Edit mode (POST /api/edit): the reference is the photo to change, not a person to place in a new scene;
    # it is shown to the model at the size of the output, so the result keeps the photo's framing.
    edit: bool = False
    # Edit mode only: a second stored image, a close-up of the face to keep. The model sees it as a second
    # reference, which holds the identity much better than the full photo alone.
    face: UUID | None = None
    # After the image is done and the GPU is free, repaint the face with a detail pass (services/autofix.py). One pass per
    # image, never a loop; the result is a separate image in the Gallery. Costs extra GPU time, hence an opt-in switch.
    autofix: bool = False
    # A saved persona (POST /api/personas) of the caller: `{identity}` and `{body}` in the prompt are replaced by its
    # text blocks when the job is queued; the stored prompt is the expanded one (services/personas.py).
    persona: UUID | None = None

    @model_validator(mode="after")
    def check_edit(self):
        if self.edit and (self.model != "klein" or self.character is None):
            raise ValueError("edit needs model klein and the photo as character")
        if self.face is not None and not self.edit:
            raise ValueError("a face reference is only for edits")
        return self

    @property
    def output_pixels(self) -> int:
        """Pixels of the final images of the whole job, hires pass included (what the VRAM budget limits)."""
        scale = self.hires.scale if self.hires else 1
        return int(self.width * self.height * scale * scale) * self.batch


class EditRequest(BaseModel):
    """Change a photo with an instruction (FLUX.2 klein edit): "put her in a red jacket", "make it night"."""
    model_config = ConfigDict(extra="forbid")

    reference_id: UUID  # the photo, stored with POST /api/references
    prompt: str = Field(min_length=1, max_length=2000)
    face_reference_id: UUID | None = None  # optional close-up of the face to keep (a second stored image)
    autofix: bool = False
    variations: int = Field(default=1, ge=1, le=4)  # separate jobs with their own seeds
    seed: int | None = Field(default=None, ge=0, le=2147483647)  # first seed; the next ones count up
    loras: list[LoraUse] = Field(default_factory=list, max_length=MAX_LORAS)


class RecipeIn(BaseModel):
    """A named set of generation settings. The prompt is optional; seed, character and edit fields are never stored."""
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=60)
    settings: dict = Field(default_factory=dict)


class AnimateRequest(BaseModel):
    """Turn a still image of the Gallery into a short video (image to video)."""
    model_config = ConfigDict(extra="forbid")

    image: str = Field(max_length=300)
    prompt: str | None = Field(default=None, min_length=1, max_length=1000)  # the motion; default: gentle natural motion
    seconds: int = Field(default=5, ge=2, le=5)
    # standard / high: about 0.6 or 0.9 megapixels per frame, fast (4-step LoRAs). max: the size of high, without the
    # LoRAs (20 steps, CFG 3.5): wider movement (measured: not sharper skin than high), about six times slower.
    quality: Literal["standard", "high", "max"] = "standard"
    smooth: bool = False  # interpolate to twice the frames (16 -> 32 fps) with RIFE; needs its model file on the GPU node
    variations: int = Field(default=1, ge=1, le=3)  # separate jobs with their own seeds
    seed: int | None = Field(default=None, ge=0, le=2147483647)  # first seed; the next ones count up


class PersonaIn(BaseModel):
    """A fictional adult character kept as text blocks, reused in prompts through `{identity}` and `{body}`."""
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=60)
    # 'person': a fictional adult (age 18 or more, required). 'character': a non-human one (animal, mascot, creature):
    # no age. The server cannot tell what a free text describes: the form and the assistant keep characters non-human.
    kind: Literal["person", "character"] = "person"
    age: int | None = Field(default=None, ge=18, le=120)
    identity: str = Field(default="", max_length=3000)  # face, hair, eyes, marks, jewellery, make-up
    body: str = Field(default="", max_length=3000)  # build and details, kept apart: it changes more often
    outfit: str = Field(default="", max_length=3000)  # what is always worn (armour, bow...): `{outfit}`
    avoid: str = Field(default="", max_length=1000)  # things never to write (a note for the author, not a filter)
    reference_id: UUID | None = None  # an approved stored reference image of the caller
    seeds: list[int] = Field(default_factory=list, max_length=20)  # seeds of the best renders

    @field_validator("seeds")
    @classmethod
    def seeds_in_range(cls, value: list[int]) -> list[int]:
        if any(s < 0 or s > 2147483647 for s in value):
            raise ValueError("seeds must be between 0 and 2147483647")
        return value

    @model_validator(mode="after")
    def age_matches_kind(self):
        if self.kind == "person" and self.age is None:
            raise ValueError("a person needs an age of 18 or more")
        if self.kind == "character":
            self.age = None
        return self


class PromptBatch(BaseModel):
    jobs: list[Generation] = Field(min_length=1, max_length=100)


class UpscaleRequest(BaseModel):
    image: str
    scale: Literal[2, 4] = 2
    # Upscale + detail: after the enlargement, repaint the result tile by tile at low strength.
    refine: bool = False
    refine_model: str | None = Field(default=None, max_length=40)  # default: the source's model, else lustify10
    refine_strength: float | None = Field(default=None, ge=0.15, le=0.6)


class RevisionRequest(BaseModel):
    """Manual Image Corrector revision of one completed image.

    Unset prompt/negative/steps are inherited from the source generation.
    """
    model_config = ConfigDict(extra="forbid")

    image: str = Field(max_length=300)
    mode: Literal["img2img", "inpaint"]
    prompt: str | None = Field(default=None, min_length=1, max_length=4000)
    negative: str | None = Field(default=None, max_length=4000)
    denoise: float | None = Field(default=None, ge=0.2, le=1.0)
    seed: int | None = Field(default=None, ge=0, le=2147483647)
    steps: int | None = Field(default=None, ge=1, le=100)
    # Grayscale PNG, base64, same size as the source; white = repaint.
    mask: str | None = Field(default=None, max_length=8_000_000)
    mask_grow: int = Field(default=8, ge=0, le=64)
    mask_feather: int = Field(default=8, ge=0, le=31)
    # Inpaint only: repaint each masked area at working resolution (crop, enlarge, repaint, paste back)
    # instead of at the size it has in the image. Adds detail to small faces and hands.
    detail: bool = False

    @model_validator(mode="after")
    def check_mode(self):
        if self.mode == "inpaint" and not self.mask:
            raise ValueError("inpaint requires a mask")
        if self.detail and self.mode != "inpaint":
            raise ValueError("detail requires inpaint mode")
        if self.mode == "img2img" and self.mask:
            raise ValueError("img2img does not take a mask")
        if self.mode == "img2img" and self.denoise is not None and self.denoise > 0.9:
            raise ValueError("img2img denoise must be at most 0.9")
        return self


class UpscaleUpload(BaseModel):
    """An image to enlarge as it is (no generation): PNG, JPEG or WebP, base64, ~12 MB decoded at most."""
    model_config = ConfigDict(extra="forbid")

    image: str = Field(min_length=1, max_length=16_000_000)
    scale: Literal[2, 4] = 2
    name: str = Field(default="", max_length=80)  # file name, only shown next to the result
    refine: bool = False
    refine_model: str | None = Field(default=None, max_length=40)
    refine_strength: float | None = Field(default=None, ge=0.15, le=0.6)


class ReferenceUpload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # PNG, JPEG or WebP, base64. Re-encoded server-side; ~12 MB decoded at most.
    image: str = Field(min_length=1, max_length=16_000_000)


class ReferenceGeneration(BaseModel):
    """img2img from an uploaded reference. Size always follows the reference."""
    model_config = ConfigDict(extra="forbid")

    reference_id: UUID
    model: ModelId = "pony"
    prompt: str = Field(min_length=1, max_length=4000)
    negative: str = Field(default="", max_length=4000)
    denoise: float = Field(default=0.6, ge=0.2, le=0.9)
    steps: int = Field(default=25, ge=1, le=100)
    cfg: float = Field(default=6, ge=1, le=20)
    seed: int | None = Field(default=None, ge=0, le=2147483647)
    sampler: Literal["euler", "euler_ancestral", "dpmpp_2m", "dpmpp_2m_sde", "dpmpp_sde", "res_multistep"] = "euler"
    scheduler: Literal["normal", "karras", "simple", "sgm_uniform"] = "normal"
    clip_skip: Literal[1, 2] | None = None
    loras: list[LoraUse] = Field(default_factory=list, max_length=MAX_LORAS)


class GalleryRef(BaseModel):
    model_config = ConfigDict(extra="forbid")
    job_id: UUID
    image: str = Field(min_length=1, max_length=300)


class GalleryBulk(BaseModel):
    """The same hide / show / delete as POST /generations/{id}/gallery, for many images at once."""
    model_config = ConfigDict(extra="forbid")
    action: Literal["hide", "show", "delete"]
    items: list[GalleryRef] = Field(min_length=1, max_length=100)


class GalleryUpdate(BaseModel):
    image: str
    rating: int | None = Field(default=None, ge=0, le=5)
    note: str | None = Field(default=None, max_length=1000)
    hidden: bool | None = None
    delete: bool = False
