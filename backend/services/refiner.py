"""Evaluator -> Prompter: apply a language model's tag edits to an existing prompt.

The model only proposes edits (remove / add); this module applies them
deterministically. It can remove only tags that are really in the prompt, never
touches quality, score, rating, source or people-count tags, never adds explicit
content tags, and keeps the result within the prompt length limit.
"""

import re

MAX_PROMPT = 4000
_PROTECTED = re.compile(
    r"^(score \d.*|score|source .+|rating .+|masterpiece|best quality|amazing quality|good quality|"
    r"high quality|newest|absurdres|highres|very aesthetic|solo|\d+\s?(girl|boy|girls|boys|other|others)|no humans)$")
_EXPLICIT = re.compile(r"\b(nsfw|nude|naked|explicit|nipples|topless|sex)\b")


def key(tag: str) -> str:
    return re.sub(r"\s+", " ", tag.replace("_", " ").strip().lower())


def _split(text: str) -> list[str]:
    return [tag.strip() for tag in text.split(",") if tag.strip()]


def _protected(tag: str) -> bool:
    return bool(_PROTECTED.match(key(tag)))


def _join(tags: list[str]) -> str:
    return ", ".join(tags)


def _add(tags: list[str], additions: list[str], *, positive: bool) -> list[str]:
    present = {key(tag) for tag in tags}
    added: list[str] = []
    for raw in additions:
        tag = raw.strip().strip(",")
        k = key(tag)
        if not tag or "," in tag or k in present:
            continue
        if positive and (_protected(tag) or re.match(r"^(score|source|rating) ", k) or _EXPLICIT.search(k)):
            continue
        if len(_join([*tags, *added, tag])) > MAX_PROMPT:
            break
        present.add(k)
        added.append(tag)
    return added


def apply_edits(prompt: str, negative: str, edits: dict) -> dict:
    wanted = {key(tag) for tag in edits["remove"]}
    kept, removed = [], []
    for tag in _split(prompt):
        if key(tag) in wanted and not _protected(tag):
            removed.append(tag)
        else:
            kept.append(tag)
    added_positive = _add(kept, edits["add_positive"], positive=True)
    negative_tags = _split(negative)
    added_negative = _add(negative_tags, edits["add_negative"], positive=False)
    return {
        "positive_prompt": _join([*kept, *added_positive]),
        "negative_prompt": _join([*negative_tags, *added_negative]),
        "removed": removed, "added_positive": added_positive, "added_negative": added_negative,
    }
