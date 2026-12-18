"""Per-checkpoint prompt profiles: model-specific prompts and parameters from a model draft."""

import pytest

PONY_PREFIX = "score_9, score_8_up, score_7_up, score_6_up, score_5_up, score_4_up"
DRAFT = {
    "female": 1, "male": 0,
    "subjects": ["elf warrior"],
    "details": ["silver armor", "long blonde hair", "pointy ears"],
    "action": ["holding sword"],
    "setting": ["autumn forest", "falling leaves"],
    "time_weather": ["sunset"],
    "framing": ["full body"],
    "lighting": ["warm lighting"],
    "medium": "",
    "style": "anime",
    "aspect": "portrait",
    "avoid": ["boats", "text"],
    "alt_lighting": ["moonlight"],
    "alt_framing": ["upper body", "from below"],
    "notes": "Ho scelto una luce calda contro la foresta.",
}
BODY = ("1girl, solo, elf warrior, silver armor, long blonde hair, pointy ears, holding sword, autumn forest, "
        "falling leaves, sunset, full body, warm lighting")


def test_pony_uses_full_score_prefix_source_and_safe_rating():
    from backend.services.model_profiles import compose

    p = compose("pony", DRAFT)
    assert p["positive_prompt"] == f"{PONY_PREFIX}, {BODY}, source_anime, rating_safe"
    # Pony V6 needs no quality negatives; only what the brief excludes.
    assert p["negative_prompt"].startswith("boats, text")
    assert p["suggested_params"] == {"steps": 25, "cfg": 6.0, "sampler": "euler_ancestral", "scheduler": "normal",
                                     "width": 832, "height": 1216}
    assert p["notes"] == DRAFT["notes"]


def test_wai_appends_quality_tags_and_uses_official_negative():
    from backend.services.model_profiles import compose

    p = compose("wai", {**DRAFT, "aspect": "landscape", "style": "painterly", "medium": "watercolor (medium)"})
    assert p["positive_prompt"] == f"{BODY}, watercolor (medium), masterpiece, best quality, amazing quality"
    assert p["negative_prompt"].startswith("bad quality, worst quality, worst detail, sketch, censor, nsfw, boats, text")
    params = p["suggested_params"]
    assert (params["sampler"], params["scheduler"], params["width"], params["height"]) == \
        ("euler_ancestral", "normal", 1216, 832)
    assert 15 <= params["steps"] <= 30 and 5 <= params["cfg"] <= 7
    assert "score_9" not in p["positive_prompt"] and "rating_safe" not in p["positive_prompt"]


def test_variants_change_only_lighting_or_only_framing():
    from backend.services.model_profiles import compose

    lit, framed = compose("wai", DRAFT)["variants"]
    assert lit == BODY.replace("warm lighting", "moonlight") + ", masterpiece, best quality, amazing quality"
    assert framed == BODY.replace("full body", "upper body, from below") + ", masterpiece, best quality, amazing quality"


@pytest.mark.parametrize(("female", "male", "tags"), [
    (0, 0, "no humans"),
    (1, 0, "1girl, solo"),
    (0, 1, "1boy, solo"),
    (2, 0, "2girls"),
    (1, 1, "1girl, 1boy"),
    (7, 0, "6+girls"),
])
def test_people_count_tags(female, male, tags):
    from backend.services.model_profiles import compose

    p = compose("wai", {**DRAFT, "female": female, "male": male, "subjects": ["lighthouse"], "details": [],
                        "action": []})
    assert p["positive_prompt"].startswith(tags + ", lighthouse")


def test_no_people_also_drops_person_tags_the_model_wrote():
    from backend.services.model_profiles import compose

    p = compose("wai", {**DRAFT, "female": 0, "male": 0, "subjects": ["lighthouse", "1girl"],
                        "details": ["solo", "standing"], "action": []})
    assert p["positive_prompt"].startswith("no humans, lighthouse, standing")
    assert "1girl" not in p["positive_prompt"] and "solo" not in p["positive_prompt"]


def test_non_anime_styles_get_no_pony_source_tag():
    from backend.services.model_profiles import compose

    assert "source_" not in compose("pony", {**DRAFT, "style": "realistic"})["positive_prompt"]
    assert compose("pony", {**DRAFT, "style": "cartoon"})["positive_prompt"].endswith("source_cartoon, rating_safe")


@pytest.mark.parametrize("leak", [
    ["score_9", "score_8_up", "masterpiece", "best quality", "a castle"],
    ["rating_explicit", "source_furry", "nsfw", "a castle"],
    ["a castle", "high quality", "worst quality", "amazing quality", "explicit"],
])
def test_model_written_control_tags_are_stripped(leak):
    from backend.services.model_profiles import compose

    for model in ("pony", "wai"):
        p = compose(model, {**DRAFT, "subjects": leak, "avoid": ["nsfw", "score_4"]})
        body = p["positive_prompt"].replace(PONY_PREFIX, "")
        for tag in ("score_8_up", "rating_explicit", "source_furry", "explicit", "worst quality", "high quality"):
            assert tag not in body, (model, tag, body)
        assert body.count("a castle") == 1
        assert body.count("masterpiece") == (1 if model == "wai" else 0)
        assert "score_4" not in p["negative_prompt"]


def test_duplicate_tags_are_removed_case_insensitively():
    from backend.services.model_profiles import compose

    p = compose("wai", {**DRAFT, "details": ["Red Hair", "silver armor", "red hair"], "avoid": ["Sketch", "boats"]})
    assert p["positive_prompt"].lower().count("red hair") == 1 and p["positive_prompt"].count("silver armor") == 1
    assert p["negative_prompt"].count("sketch") == 1 and "Sketch" not in p["negative_prompt"]


def test_medium_named_in_the_brief_wins_over_the_model():
    from backend.services.model_profiles import compose

    # Seen on the 4090: "acquerello" came back as "acrylic (medium)".
    draft = {**DRAFT, "medium": "acrylic (medium)", "details": ["acrylic", "silver armor"]}
    p = compose("wai", draft, brief="Un faro al tramonto, acquerello, senza persone")
    assert "watercolor (medium)" in p["positive_prompt"]
    assert "acrylic" not in p["positive_prompt"]
    assert "oil painting (medium)" in compose("wai", DRAFT, brief="A harbour, oil on canvas")["positive_prompt"]
    assert "oil painting (medium)" in compose("pony", DRAFT, brief="Un porto, pittura a olio")["positive_prompt"]
    # No medium in the brief: the model's choice stands.
    assert "acrylic (medium)" in compose("wai", draft, brief="Un faro al tramonto")["positive_prompt"]


def test_empty_content_is_rejected():
    from backend.services.model_profiles import compose

    empty = {**DRAFT, "female": 0, "male": 0, "subjects": ["masterpiece"], "details": [], "action": [],
             "setting": [], "time_weather": [], "framing": [], "lighting": [], "medium": ""}
    with pytest.raises(ValueError):
        compose("pony", empty)


# --- photographic checkpoints: natural-language people, no booru tags ---------------------------

PHOTO = ("lustify",)


def test_every_checkpoint_is_declared_once_everywhere():
    from typing import get_args

    from backend import config
    from backend.models import Generation, ModelId
    from backend.services.model_profiles import PROFILES

    ids = set(get_args(ModelId))
    assert ids == set(config.MODELS) == set(PROFILES) == set(get_args(Generation.model_fields["model"].annotation))
    assert config.MODELS["lustify"] == "lustifyNSFWCheckpoint_zenithV9.safetensors"
    assert not {"realvis", "juggernaut", "cyberpony"} & ids  # removed 2026-12-12 / 2026-12-14; their old jobs only live in the history


@pytest.mark.parametrize("model", PHOTO)
def test_photo_models_describe_people_in_words_without_quality_or_booru_tags(model):
    from backend.services.model_profiles import compose

    p = compose(model, {**DRAFT, "style": "realistic"})
    text = p["positive_prompt"]
    assert text.startswith("a woman, elf warrior, silver armor")
    for leaked in ("1girl", "solo", "score_", "rating_", "source_", "masterpiece", "best quality"):
        assert leaked not in text
    assert "nsfw" in p["negative_prompt"] and "boats, text" in p["negative_prompt"]


@pytest.mark.parametrize(("female", "male", "words"), [
    (0, 0, ""), (1, 0, "a woman"), (0, 1, "a man"), (2, 0, "two women"), (0, 3, "three men"),
    (1, 1, "a woman and a man"), (2, 1, "two women and a man"), (7, 0, "a group of women"),
])
def test_photo_people_words(female, male, words):
    from backend.services.model_profiles import compose

    p = compose("lustify", {**DRAFT, "female": female, "male": male, "subjects": ["lighthouse"], "details": [],
                               "action": []})
    assert p["positive_prompt"].startswith((words + ", " if words else "") + "lighthouse")
    assert "no people" not in p["positive_prompt"] or words == ""


def test_photo_profiles_follow_their_model_cards():
    from backend.services.model_profiles import compose

    lus = compose("lustify", {**DRAFT, "style": "realistic", "avoid": []})
    # Lustify ZENITH v9 card: DPM++ 2M SDE Karras, ~30 steps, CFG 3.5.
    params = lus["suggested_params"]
    assert (params["sampler"], params["scheduler"], params["steps"], params["cfg"]) == ("dpmpp_2m_sde", "karras", 30, 3.5)
    assert lus["positive_prompt"].endswith("photograph") and "bad anatomy" in lus["negative_prompt"]


@pytest.mark.parametrize("model", PHOTO)
def test_photo_models_strip_model_written_control_tags(model):
    from backend.services.model_profiles import compose

    p = compose(model, {**DRAFT, "subjects": ["masterpiece", "score_9", "rating_explicit", "a castle"],
                        "details": [], "action": []})
    assert "score_9" not in p["positive_prompt"] and "rating_explicit" not in p["positive_prompt"]
    assert "a castle" in p["positive_prompt"]


# --- the Safe switch: the profile's own safe defaults are optional, nothing else changes ----------

ALL = ("pony", "wai", "zimage", "lustify")


@pytest.mark.parametrize("model", ALL)
def test_safe_is_the_default_and_unsafe_only_drops_the_safe_defaults(model):
    from backend.services.model_profiles import compose

    safe, unsafe = compose(model, DRAFT), compose(model, DRAFT, safe=False)
    assert safe == compose(model, DRAFT, safe=True)
    assert "rating_safe" not in unsafe["positive_prompt"] and "nsfw" not in unsafe["negative_prompt"]
    assert ("rating_safe" in safe["positive_prompt"]) == (model == "pony")
    # Z-Image runs at cfg 1, where a negative has no effect: it has no safe default to switch.
    assert ("nsfw" in safe["negative_prompt"]) == (model in ("wai", "lustify"))
    # Same prompt otherwise: quality tags, source tag, sampler and the brief's own exclusions stay.
    strip = lambda text: ", ".join(t for t in text.split(", ") if t not in ("rating_safe", "nsfw"))  # noqa: E731
    assert strip(safe["positive_prompt"]) == unsafe["positive_prompt"]
    assert strip(safe["negative_prompt"]) == unsafe["negative_prompt"]
    assert safe["suggested_params"] == unsafe["suggested_params"] and safe["variants"][0].count("score_9") == \
        unsafe["variants"][0].count("score_9")


def test_unsafe_negative_bases():
    from backend.services.model_profiles import compose

    plain = {**DRAFT, "avoid": []}
    from backend.services.model_profiles import derived_negative

    def base(model):  # the profile's own negative, without the scene-derived part
        parts = compose(model, plain, safe=False)["negative_prompt"].split(", ")
        return ", ".join(t for t in parts if t and t not in derived_negative(plain))

    assert base("wai") == "bad quality, worst quality, worst detail, sketch, censor"
    assert base("lustify") == "lowres, watermark"  # its own negative, minus what the scene already derives


@pytest.mark.parametrize("model", ALL)
def test_unsafe_keeps_adult_tags_the_model_wrote_but_never_its_quality_or_score_tags(model):
    from backend.services.model_profiles import compose

    draft = {**DRAFT, "subjects": ["nsfw", "rating_explicit", "a castle", "score_9", "masterpiece", "source_furry"],
             "avoid": ["nsfw", "score_4"]}
    unsafe = compose(model, draft, safe=False)
    assert "nsfw" in unsafe["positive_prompt"] and "rating_explicit" in unsafe["positive_prompt"]
    for tag in ("masterpiece", "source_furry"):
        assert (tag in unsafe["positive_prompt"]) == (tag == "masterpiece" and model == "wai")
    assert unsafe["positive_prompt"].count("score_9") == (1 if model == "pony" else 0)
    safe = compose(model, draft)
    assert "rating_explicit" not in safe["positive_prompt"] and "nsfw" not in safe["positive_prompt"]


def test_zimage_profile_and_workflow():
    from backend import config
    from backend.models import Generation
    from backend.services import comfyui
    from backend.services.model_profiles import compose

    p = compose("zimage", {**DRAFT, "style": "realistic"})
    assert p["suggested_params"]["steps"] == 8 and p["suggested_params"]["cfg"] == 1.0
    assert (p["suggested_params"]["sampler"], p["suggested_params"]["scheduler"]) == ("euler", "simple")
    assert p["negative_prompt"] == "" or "nsfw" not in p["negative_prompt"]
    for leaked in ("1girl", "score_", "rating_", "masterpiece"):
        assert leaked not in p["positive_prompt"]
    sp = p["suggested_params"]
    graph = comfyui.workflow(Generation(model="zimage", prompt="a lighthouse", negative="blurry", width=sp["width"],
                                        height=sp["height"], steps=8, cfg=1.0, sampler="euler", scheduler="simple"))
    kinds = {n["class_type"] for n in graph.values()}
    assert "CheckpointLoaderSimple" not in kinds and {"UNETLoader", "CLIPLoader", "VAELoader", "ModelSamplingAuraFlow",
                                                      "ConditioningZeroOut", "EmptySD3LatentImage"} <= kinds
    assert graph["20"]["inputs"]["type"] == "lumina2" and graph["20"]["inputs"]["clip_name"] == config.ZIMAGE_TEXT_ENCODER
    ks = graph["5"]["inputs"]
    assert ks["model"] == ["22", 0] and graph["6"]["inputs"]["vae"] == ["21", 0] and ks["negative"] == ["3", 0]
    assert graph["2"]["inputs"]["clip"] == ["20", 0] and graph["3"]["inputs"]["conditioning"] == ["2", 0]
    for node in graph.values():  # every reference points at an existing node
        for value in node["inputs"].values():
            if isinstance(value, list) and len(value) == 2 and isinstance(value[0], str):
                assert value[0] in graph


def test_zimage_revision_graphs_use_its_loaders_and_vae():
    from backend.services import comfyui

    s = {"model": "zimage", "prompt": "a lighthouse", "negative": "", "seed": 1, "steps": 8, "cfg": 1.0,
         "sampler": "euler", "scheduler": "simple", "denoise": 0.6}
    for mask in (None, "mask.png"):
        graph = comfyui.revision_workflow(s, "src.png", mask)
        assert graph["11"]["inputs"]["vae"] == ["21", 0] and graph["6"]["inputs"]["vae"] == ["21", 0]
        assert graph["5"]["inputs"]["model"] == ["22", 0]


def test_sdxl_workflow_unchanged_by_the_loader_split():
    from backend.models import Generation
    from backend.services import comfyui

    graph = comfyui.workflow(Generation(model="wai", prompt="x", negative="y"))
    assert graph["1"]["class_type"] == "CheckpointLoaderSimple" and graph["4"]["class_type"] == "EmptyLatentImage"
    assert graph["5"]["inputs"]["model"] == ["1", 0] and graph["6"]["inputs"]["vae"] == ["1", 2]


def test_zimage_prompt_is_prose_and_variants_change_one_thing():
    from backend.services.model_profiles import compose

    p = compose("zimage", {**DRAFT, "style": "realistic", "medium": "oil painting (medium)", "female": 1, "male": 1,
                           "subjects": ["woman in her thirties"], "details": ["short dark hair", "grey wool coat"],
                           "action": ["waiting for a tram"], "setting": ["rainy street"], "time_weather": ["evening"],
                           "framing": ["medium shot"], "lighting": ["warm shop window light"]})
    assert p["positive_prompt"] == (
        "A woman and a man, woman in her thirties with short dark hair and grey wool coat, waiting for a tram. "
        "The scene is set in rainy street and evening. Framed as medium shot, lit by warm shop window light. "
        "Style: oil painting.")
    assert p["positive_prompt"].count(", ") <= 8 and "(medium)" not in p["positive_prompt"]
    light, frame = p["variants"]
    assert "lit by " + DRAFT["alt_lighting"][0] in light and "warm shop window light" not in light
    assert light.replace(DRAFT["alt_lighting"][0], "warm shop window light") == p["positive_prompt"]
    assert "Framed as " + DRAFT["alt_framing"][0] in frame and "medium shot" not in frame


def test_zimage_prose_skips_empty_slots_and_control_tags():
    from backend.services.model_profiles import compose

    p = compose("zimage", {**DRAFT, "female": 0, "male": 0, "subjects": ["lighthouse", "score_9"], "details": [],
                           "action": [], "setting": [], "time_weather": ["sunset"], "framing": [], "lighting": [],
                           "medium": ""})
    assert p["positive_prompt"] == "Lighthouse. The scene is set in sunset."
    unsafe = compose("zimage", {**DRAFT, "female": 1, "male": 0, "subjects": ["nsfw", "rating_explicit"], "details": [],
                                "action": [], "setting": [], "time_weather": [], "framing": [], "lighting": [],
                                "medium": ""}, safe=False)
    assert unsafe["positive_prompt"] == "A woman, nsfw, rating_explicit."
    one = compose("zimage", {**DRAFT, "female": 1, "male": 0, "subjects": ["woman in her thirties"], "details": [],
                             "action": [], "setting": [], "time_weather": [], "framing": [], "lighting": [], "medium": ""})
    assert one["positive_prompt"] == "Woman in her thirties."
    assert "nsfw" not in compose("zimage", {**DRAFT, "subjects": ["nsfw", "a castle"]})["positive_prompt"]


@pytest.mark.parametrize("safe", [True, False])
@pytest.mark.parametrize("model", ALL)
def test_every_profile_composes_a_valid_api_proposal(model, safe):
    """The endpoint validates compose() output against PromptProposal: a profile it rejects is a 502."""
    from backend.routers.assisted import PromptProposal
    from backend.services.model_profiles import compose

    PromptProposal.model_validate(compose(model, DRAFT, safe=safe))


def test_progress_phases_cover_the_lazy_model_loads():
    from backend.services.comfyui import executing_phase

    assert [executing_phase(n) for n in ("1", "20", "21", "22")] == ["loading"] * 4
    assert executing_phase("2") == executing_phase("3") == "encoding"
    assert executing_phase("5") == "loading"  # the diffusion model reaches the GPU before the first step
    assert [executing_phase(n) for n in ("6", "7", "None", "11")] == ["decoding", "saving", "saving", "processing"]


def test_dynamic_negative_follows_the_scene():
    from backend.services.model_profiles import compose, derived_negative

    base = {**DRAFT, "avoid": [], "style": "realistic", "female": 1, "male": 0, "details": [], "action": []}
    assert derived_negative(base) == ["bad anatomy", "illustration", "cartoon", "drawing", "anime"]
    hands = {**base, "action": ["holding umbrella"], "female": 1, "male": 1}
    assert derived_negative(hands)[:4] == ["bad anatomy", "extra fingers", "bad hands", "extra people"]
    empty = {**base, "female": 0, "male": 0, "style": "anime"}
    assert derived_negative(empty) == ["people", "person", "photorealistic", "3d render", "realistic"]
    for model in ("pony", "wai", "lustify"):
        negative = compose(model, {**base, "avoid": ["boats"]})["negative_prompt"].split(", ")
        assert negative.index("boats") < negative.index("illustration")  # the brief's exclusions come first
    assert compose("wai", base)["negative_prompt"].startswith("bad quality, worst quality")


def test_dynamic_negative_never_cancels_the_positive_prompt():
    from backend.services.model_profiles import compose

    draft = {**DRAFT, "style": "realistic", "subjects": ["woman"], "details": ["oil painting on the wall", "anime poster"],
             "medium": "", "avoid": ["Woman", "text", "text"], "action": []}
    negative = compose("lustify", draft)["negative_prompt"].split(", ")
    assert "woman" not in [n.lower() for n in negative] and negative.count("text") == 1
    assert "anime" not in negative and "drawing" in negative  # "anime" is in the positive prompt, "drawing" is not


def test_zimage_writes_no_negative():
    from backend.services.model_profiles import compose

    assert compose("zimage", {**DRAFT, "avoid": ["extra fingers"]})["negative_prompt"] == ""


def test_frontend_checkpoint_defaults_match_the_backend_profiles():
    """Create applies these on a checkpoint change; they must stay the profile values."""
    import re
    from pathlib import Path

    from backend.services.model_profiles import PROFILES

    source = (Path(__file__).resolve().parent.parent / "frontend/src/services/checkpoints.ts").read_text()
    for model, p in PROFILES.items():
        found = re.search(rf"id: '{model}'.*?params: \{{ steps: (\d+), cfg: ([\d.]+), sampler: '(\w+)', scheduler: '(\w+)'",
                          source, re.S)
        assert found, model
        assert (int(found[1]), float(found[2]), found[3], found[4]) == (p.steps, p.cfg, p.sampler, p.scheduler), model


def test_lustify10_uses_the_krea2_loaders_without_an_extra_shift_node():
    from backend import config
    from backend.models import Generation
    from backend.services import comfyui
    from backend.services.model_profiles import compose

    g = comfyui.workflow(Generation(model="lustify10", prompt="x", seed=1, steps=8, cfg=1, sampler="euler", scheduler="simple"))
    assert g["1"]["class_type"] == "UNETLoader" and g["1"]["inputs"]["unet_name"] == config.MODELS["lustify10"]
    assert g["20"]["inputs"] == {"clip_name": "qwen3vl_4b_fp8_scaled.safetensors", "type": "krea2", "device": "default"}
    assert g["21"]["inputs"]["vae_name"] == "qwen_image_vae.safetensors"
    assert "22" not in g and g["5"]["inputs"]["model"] == ["1", 0]  # Krea 2 carries its own sampling shift
    assert g["4"]["class_type"] == "EmptySD3LatentImage" and g["3"]["class_type"] == "ConditioningZeroOut"
    p = compose("lustify10", {**DRAFT, "aspect": "portrait"})
    assert (p["suggested_params"]["width"], p["suggested_params"]["height"]) == (1024, 1536)
    assert p["negative_prompt"] == "" and p["suggested_params"]["steps"] == 8 and p["suggested_params"]["cfg"] == 1.0
    assert compose("wai", {**DRAFT, "aspect": "portrait"})["suggested_params"]["height"] == 1216  # others unchanged
    lora = comfyui.workflow(Generation(model="lustify10", prompt="x", seed=1,
                                       loras=[{"name": "a.safetensors", "weight": 0.5}]))
    assert lora["30"]["inputs"]["clip"] == ["20", 0] and lora["5"]["inputs"]["model"] == ["30", 0]


def test_klein_uses_the_flux2_loaders_and_latent():
    from backend import config
    from backend.models import Generation
    from backend.services import comfyui
    from backend.services.model_profiles import compose

    g = comfyui.workflow(Generation(model="klein", prompt="x", seed=1, steps=4, cfg=1, sampler="euler", scheduler="simple"))
    assert g["1"]["inputs"]["unet_name"] == config.MODELS["klein"] == "flux-2-klein-9b.safetensors"
    assert g["20"]["inputs"] == {"clip_name": "qwen_3_8b_fp8mixed.safetensors", "type": "flux2", "device": "default"}
    assert g["21"]["inputs"]["vae_name"] == "flux2-vae.safetensors"
    assert "22" not in g and g["4"]["class_type"] == "EmptyFlux2LatentImage" and g["3"]["class_type"] == "ConditioningZeroOut"
    assert comfyui.workflow(Generation(model="zimage", prompt="x", seed=1))["4"]["class_type"] == "EmptySD3LatentImage"
    assert comfyui.workflow(Generation(model="wai", prompt="x", seed=1))["4"]["class_type"] == "EmptyLatentImage"
    p = compose("klein", {**DRAFT, "aspect": "portrait"})
    assert (p["suggested_params"]["width"], p["suggested_params"]["height"], p["suggested_params"]["steps"]) == (1024, 1536, 4)
    assert p["negative_prompt"] == ""
