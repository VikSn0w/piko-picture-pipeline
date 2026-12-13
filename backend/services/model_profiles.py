"""Per-checkpoint prompt profiles for the Prompt Generator.

The language model only extracts the facts of the brief into slots (people
count, subjects, details, action, setting, time/weather, framing, lighting,
medium, plus one alternative lighting and framing). Everything else is done
here, deterministically, because a 4B model does not reliably reproduce
control strings, keep counts consistent, or vary one thing at a time:

- people count tags (1girl, solo, no humans, ...) derived from the counts;
- canonical Danbooru order of the content tags;
- the checkpoint's quality/rating/source tags, base negative and sampling
  parameters, from its model card;
- variants that swap only the lighting or only the framing slot, so they
  cannot contradict the brief.

Sources (2026-12-09):
- Pony Diffusion V6 XL model card: full score_9…score_4_up prefix, natural
  language and tags, source_*/rating_* tags, Euler a, 25 steps, 1024 px,
  clip skip 2, no negative needed, no "masterpiece"-style tags. No CFG given.
  Clip skip needs no node here: ComfyUI's SDXL text encoder already uses the
  penultimate layer (A1111's "clip skip 2"). Checked on the 4090: adding
  CLIPSetLastLayer(-2) gave a near-identical image for the same seed.
- WAI-illustrious-SDXL v17 model card: append "masterpiece, best quality,
  amazing quality", negative "bad quality, worst quality, worst detail,
  sketch, censor" (+ "nsfw" to filter), Euler a, 15–30 steps, CFG 5–7,
  >= 1024 px; few quality tags and short negatives.
- RealVisXL V5.0 model card (SG161222, openrail++): photorealism; DPM++ SDE
  Karras with 30+ steps, its recommended negative (hands, anatomy, face
  asymmetry). No quality tags and no CFG given: the studio default is kept.
- Juggernaut XL v9 model card (RunDiffusion, OpenRAIL-M): DPM++ 2M Karras,
  30-40 steps, CFG 3-7, 832 x 1216; "start with no negative prompt";
  photographic keywords such as "hyperdetailed photography". The two photo
  checkpoints are not Danbooru models: people are written in words ("a
  woman", "two men") and no booru, score or quality tags are added. A brief
  that asks for anime or cartoon art is better served by Pony or WAI.
- Z-Image-Turbo (Tongyi-MAI, Apache-2.0; ComfyUI repack of Comfy-Org): 6B
  distilled DiT, Qwen3-4B text encoder, 8 steps at cfg 1 (euler, simple).
  At cfg 1 the negative prompt has no effect, so the profile carries none.
  Natural-language prompts, no quality, score or booru tags. The text
  encoder is bilingual (English and Chinese). The prompt is assembled as
  sentences from the same draft slots (no extra model call, no new field):
  subject and details, setting, framing and lighting.
- Dynamic negative: base negative of the profile + what the brief excludes
  (the model's `avoid` slot) + flaws derived from the scene by fixed rules
  (anatomy when people are present, hands only when the scene uses them, the
  style opposite, people for scenes without any). A 4B model asked to invent
  these contradicted the brief (it excluded "text" for a sign that reads
  OPEN), so they are not left to it. Anything the positive prompt asks for
  is dropped from the negative. Z-Image (cfg 1) writes no negative at all.
- Lustify ZENITH V9 (SDXL, creator's card): DPM++ 2M SDE Karras, 30 steps,
  CFG 2.5-4.5, understands tags and sentences; a hires pass (1.4-1.5x, denoise
  ~0.4) is part of how it was tuned. v10 "Krea 2" is a different architecture
  (12-26 GB files) and is not wired.
- CyberRealistic Pony V18.0 (Pony V6 base): score_9, score_8_up, score_7_up
  prefix, DPM++ SDE Karras, 30+ steps, CFG 5, clip skip 2 (config.CLIP_SKIP_DEFAULT).
- Lustify v10 (Krea 2 Turbo finetune, 12B DiT, Qwen3-VL 4B encoder): the
  official Krea 2 Turbo recipe: 8 steps, CFG 1, euler / simple, negative
  zeroed, 1024-2048 px per side (hence its own resolutions). Written as
  sentences like Z-Image. The author's card text still lists the SDXL
  settings (CFG 2.5-4.5, DPM++); the author's own Comfy workflow uses 8 steps
  at CFG 1 (euler, beta), so the card text is treated as stale.
- FLUX.2 [klein] 9B (black-forest-labs, distilled, non-commercial licence;
  Qwen3-8B encoder, Flux 2 VAE): 4 steps, CFG 1, euler / simple. Checked on
  the 4090 with ComfyUI's own scheduler (Flux2Scheduler + SamplerCustomAdvanced)
  and with a plain KSampler euler/simple at the same seed: equivalent
  results, so the existing KSampler graph (img2img, inpaint, hires) is used.
  Written as sentences, no negative (cfg 1). Its training filtered NSFW
  content, so explicit prompts are expected to work worse than on Lustify.
- RealVisXL V5.0 and Juggernaut XL v9 were removed on 2026-12-12 (superseded by the
  Lustify and Krea 2 / Klein profiles); old jobs made with them stay in the history.
- Safe switch: the profile's own safe defaults (Pony's rating_safe and the
  "nsfw" negative of WAI, RealVis and Juggernaut) are applied only when
  `safe` is true, which is the default. With it off they are omitted and
  the model's own nsfw/explicit/rating_* tags are no longer stripped. Quality,
  score and source tags stay owned by the profile either way.
"""

import re
from dataclasses import dataclass
from typing import Literal

from backend.models import ModelId

Aspect = Literal["portrait", "landscape", "square"]

# SDXL ~1 MP buckets (also presets in the Create page).
RESOLUTIONS: dict[str, tuple[int, int]] = {"square": (1024, 1024), "portrait": (832, 1216), "landscape": (1216, 832)}

# Draft slots in canonical tag order (after the people count tags).
CONTENT_SLOTS = ("subjects", "details", "action", "setting", "time_weather", "framing", "lighting")


@dataclass(frozen=True)
class Profile:
    prefix: str             # placed before the content
    suffix: str             # placed after the content (style and rating tags go before it)
    negative: str           # base negative, before what the brief excludes
    sampler: str
    scheduler: str
    steps: int
    cfg: float
    natural: bool = False   # photo checkpoints: people in words instead of 1girl/solo tags
    resolutions: dict[str, tuple[int, int]] | None = None  # per aspect; None: RESOLUTIONS
    dynamic_negative: bool = True  # False: the negative has no effect (cfg 1), so none is written
    prose: bool = False     # the prompt is written as sentences instead of a comma list (Z-Image)
    safe_suffix: str = ""   # added after the suffix only in safe mode (Pony's rating_safe)
    safe_negative: str = ""  # added to the base negative only in safe mode ("nsfw")


PROFILES: dict[str, Profile] = {
    "pony": Profile(
        prefix="score_9, score_8_up, score_7_up, score_6_up, score_5_up, score_4_up",
        suffix="",
        safe_suffix="rating_safe",
        negative="",
        sampler="euler_ancestral", scheduler="normal", steps=25,
        cfg=6.0,  # not given by the model card; the studio default
    ),
    "wai": Profile(
        prefix="",
        suffix="masterpiece, best quality, amazing quality",
        negative="bad quality, worst quality, worst detail, sketch, censor",
        safe_negative="nsfw",
        sampler="euler_ancestral", scheduler="normal", steps=25, cfg=6.0,
    ),
    "lustify": Profile(
        prefix="",
        suffix="photograph",
        negative="lowres, bad anatomy, bad hands, watermark",
        safe_negative="nsfw",
        sampler="dpmpp_2m_sde", scheduler="karras", steps=30, cfg=3.5,
        natural=True,
    ),
    "cyberpony": Profile(
        prefix="score_9, score_8_up, score_7_up",
        suffix="",
        safe_suffix="rating_safe",
        negative="",
        sampler="dpmpp_sde", scheduler="karras", steps=30, cfg=5.0,
    ),
    "lustify10": Profile(
        prefix="",
        suffix="",
        negative="",
        sampler="euler", scheduler="simple", steps=8, cfg=1.0,
        natural=True, prose=True, dynamic_negative=False,
        # Krea 2 Turbo is meant for 1024-2048 px per side; below that the image turns soft.
        resolutions={"square": (1024, 1024), "portrait": (1024, 1536), "landscape": (1536, 1024)},
    ),
    "klein": Profile(
        prefix="",
        suffix="",
        negative="",
        sampler="euler", scheduler="simple", steps=4, cfg=1.0,
        natural=True, prose=True, dynamic_negative=False,
        resolutions={"square": (1024, 1024), "portrait": (1024, 1536), "landscape": (1536, 1024)},
    ),
    "zimage": Profile(
        prefix="",
        suffix="",
        negative="",
        sampler="euler", scheduler="simple", steps=8, cfg=1.0,
        natural=True, prose=True, dynamic_negative=False,
    ),
}

PONY_SOURCE = {"anime": "source_anime", "cartoon": "source_cartoon"}

# Control tags the profile owns: never taken from the model's draft.
_CONTROL = re.compile(
    r"^(score_\d(_up)?|source_\w+|rating_\w+|nsfw|explicit|questionable|sensitive|masterpiece"
    r"|(best|amazing|high|highest|top|good|normal|low|bad|worst) quality|worst detail)$",
    re.IGNORECASE,
)
# With the Safe switch off the model's own adult-content tags are kept; only the control tags the
# profile owns (score, source, quality) are still removed.
_CONTROL_UNSAFE = re.compile(
    r"^(score_\d(_up)?|source_\w+|masterpiece|(best|amazing|high|highest|top|good|normal|low|bad|worst) quality"
    r"|worst detail)$",
    re.IGNORECASE,
)
# People count tags are derived from the counts, never copied from the draft.
_PEOPLE = re.compile(r"^(\d\+?(girls?|boys?)|solo|no humans|multiple (girls|boys))$", re.IGNORECASE)

# Art media named in the brief (Italian or English) → Danbooru medium tag. A medium the
# user asked for is not left to the 4B model (seen: "acquerello" → "acrylic (medium)").
MEDIA: tuple[tuple[re.Pattern[str], str], ...] = tuple((re.compile(p, re.IGNORECASE), tag) for p, tag in (
    (r"\b(acquerell\w*|watercolou?rs?)\b", "watercolor (medium)"),
    (r"\b(pittura a olio|dipinto a olio|olio su tela|oil on canvas|oil paint\w*)\b", "oil painting (medium)"),
    (r"\b(acrilic\w*|acrylics?)\b", "acrylic paint (medium)"),
    (r"\b(guazzo|gouache)\b", "gouache (medium)"),
    (r"\b(matite colorate|colou?red pencils?)\b", "colored pencil (medium)"),
    (r"\b(a matita|grafite|graphite|pencil drawing)\b", "graphite (medium)"),
))
# Medium words the model may also scatter in other slots; dropped when the brief's medium wins.
_MEDIUM_WORDS = re.compile(r"^(acrylic|acrylics|watercolou?r|oil|oil painting|gouache|graphite|pencil|colou?red pencil)"
                           r"( \(medium\)| paint)?$", re.IGNORECASE)


def brief_medium(brief: str) -> str | None:
    found = [tag for pattern, tag in MEDIA if pattern.search(brief)]
    return found[0] if found else None


def _key(tag: str) -> str:
    return " ".join(tag.lower().split())


def _clean(tags: list[str], seen: set[str], safe: bool = True) -> list[str]:
    """Split, drop control/people tags and case-insensitive duplicates; keeps first occurrences."""
    control = _CONTROL if safe else _CONTROL_UNSAFE
    out = []
    for item in tags:
        for tag in (t.strip() for t in item.split(",")):
            key = _key(tag)
            if not tag or control.match(key) or _PEOPLE.match(key) or key in seen:
                continue
            seen.add(key)
            out.append(tag)
    return out


def people_tags(female: int, male: int) -> list[str]:
    def count(n: int, noun: str) -> list[str]:
        if n <= 0:
            return []
        return [f"6+{noun}s" if n >= 6 else f"{n}{noun}" if n == 1 else f"{n}{noun}s"]

    tags = count(female, "girl") + count(male, "boy")
    if female + male == 0:
        return ["no humans"]
    return tags + (["solo"] if female + male == 1 else [])


_NUMBER_WORDS = {2: "two", 3: "three", 4: "four", 5: "five"}


def people_words(female: int, male: int) -> list[str]:
    """People for photo checkpoints: "a woman and a man", "two women", "a group of men"."""
    def group(n: int, singular: str, plural: str) -> str:
        if n == 1:
            return f"a {singular}"
        return f"{_NUMBER_WORDS[n]} {plural}" if n in _NUMBER_WORDS else f"a group of {plural}"

    parts = [group(n, s, p) for n, s, p in ((female, "woman", "women"), (male, "man", "men")) if n > 0]
    return [" and ".join(parts)] if parts else []


_PERSON_NOUN = re.compile(r"\b(woman|man|girl|boy|lady|guy|person)\b", re.IGNORECASE)


def _join_and(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _sentence(text: str) -> str:
    return text[:1].upper() + text[1:] + "."


def _prose(draft: dict, safe: bool, override: dict[str, list[str]]) -> str:
    """The draft slots as a short descriptive paragraph, for models that read sentences better than tags."""
    seen: set[str] = set()
    slot = {name: _clean(override.get(name, draft[name]), seen, safe) for name in CONTENT_SLOTS}
    medium = _clean([draft["medium"]] if draft.get("medium") else [], seen, safe)
    people = people_words(draft["female"], draft["male"])
    if draft["female"] + draft["male"] == 1 and any(_PERSON_NOUN.search(s) for s in slot["subjects"]):
        people = []  # "a woman, woman in her thirties" says it twice
    who = ", ".join(people + slot["subjects"])
    if slot["details"]:
        who += f" with {_join_and(slot['details'])}" if who else _join_and(slot["details"])
    if slot["action"]:
        who += f", {_join_and(slot['action'])}" if who else _join_and(slot["action"])
    where = slot["setting"] + slot["time_weather"]
    camera = []
    if slot["framing"]:
        camera.append(f"framed as {_join_and(slot['framing'])}")
    if slot["lighting"]:
        camera.append(f"lit by {_join_and(slot['lighting'])}")
    sentences = [
        _sentence(who) if who else "",
        _sentence(f"The scene is set in {_join_and(where)}") if where else "",
        _sentence(", ".join(camera)) if camera else "",
        _sentence(f"Style: {_join_and([m.removesuffix(' (medium)') for m in medium])}") if medium else "",
    ]
    text = " ".join(s for s in sentences if s)
    if not text:
        raise ValueError("Draft has no content once control tags are removed")
    return text


def _positive(model: str, draft: dict, safe: bool, **override: list[str]) -> str:
    profile = PROFILES[model]
    if profile.prose:
        return _prose(draft, safe, override)
    seen: set[str] = set()
    body = [tag for slot in CONTENT_SLOTS for tag in _clean(override.get(slot, draft[slot]), seen, safe)]
    body += _clean([draft["medium"]] if draft.get("medium") else [], seen, safe)
    if not body:
        raise ValueError("Draft has no content once control tags are removed")
    extra = [PONY_SOURCE[draft["style"]]] if model in ("pony", "cyberpony") and draft["style"] in PONY_SOURCE else []
    people = people_words if profile.natural else people_tags
    parts = (profile.prefix, *people(draft["female"], draft["male"]), *body, *extra, profile.suffix, profile.safe_suffix if safe else "")
    return ", ".join(p for p in parts if p)


_HANDS = re.compile(r"\b(hands?|fingers?|holding|holds|gesture|gesturing|waving|carrying|pointing|reaching|typing|"
                    r"playing|gloves?|writing|painting|drinking|eating|touching|clasped|handshake)\b", re.IGNORECASE)
_STYLE_OPPOSITE = {
    "realistic": ["illustration", "cartoon", "drawing", "anime"],
    "anime": ["photorealistic", "3d render", "realistic"],
    "cartoon": ["photorealistic", "3d render"],
    "painterly": ["photo", "photorealistic", "3d render"],
}


def derived_negative(draft: dict) -> list[str]:
    """Flaws this scene is prone to, from fixed rules over the draft (not from the language model)."""
    people = draft["female"] + draft["male"]
    scene = " ".join(t for slot in CONTENT_SLOTS for t in draft[slot])
    tags: list[str] = []
    if people == 0:
        tags += ["people", "person"]
    else:
        tags.append("bad anatomy")
        if _HANDS.search(scene):
            tags += ["extra fingers", "bad hands"]
        if people > 1:
            tags.append("extra people")
    tags += _STYLE_OPPOSITE.get(draft["style"], [])
    return tags[:6]


def compose(model: str, draft: dict, brief: str = "", safe: bool = True) -> dict:
    """PromptProposal fields (positive/negative/params/variants/notes) from a validated model draft."""
    profile = PROFILES[model]
    medium = brief_medium(brief)
    if medium:
        strip = lambda tags: [t for t in tags if not _MEDIUM_WORDS.match(_key(t))]  # noqa: E731
        draft = {**draft, **{slot: strip(draft[slot]) for slot in CONTENT_SLOTS}, "medium": medium}
    base = [t.strip() for t in profile.negative.split(",") if t.strip()]
    if safe and profile.safe_negative:
        base.append(profile.safe_negative)
    seen = {_key(t) for t in base}
    avoid = _clean(list(draft.get("avoid", [])), seen=seen, safe=safe)
    avoid += _clean(derived_negative(draft), seen=seen, safe=safe)
    # A negative that names something the positive prompt asks for would cancel it: drop it.
    positive = _positive(model, draft, safe).lower()
    avoid = [t for t in avoid if not re.search(rf"(?<![\w]){re.escape(_key(t))}(?![\w])", positive)]
    if not profile.dynamic_negative:
        base, avoid = [], []
    width, height = (profile.resolutions or RESOLUTIONS)[draft["aspect"]]
    return {
        "positive_prompt": _positive(model, draft, safe),
        "negative_prompt": ", ".join(base + avoid),
        "suggested_params": {
            "steps": profile.steps, "cfg": profile.cfg, "sampler": profile.sampler,
            "scheduler": profile.scheduler, "width": width, "height": height,
        },
        # One change each, so a variant can never contradict the brief.
        "variants": [
            _positive(model, draft, safe, lighting=draft["alt_lighting"]),
            _positive(model, draft, safe, framing=draft["alt_framing"]),
        ],
        "notes": draft.get("notes", ""),
    }
