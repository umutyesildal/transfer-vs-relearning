"""Offline parser for a prospective bilingual generation panel.

This is not the historical candidate-ranking scorer and does not run a model.
Only a complete registered EN/TR answer surface is accepted. Prose is not
searched for the gold string. The caller must scope the registry by relation.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata
from collections.abc import Mapping, Sequence

POLICY_ID = "bilingual_complete_surface_v1_draft"
MAX_RESPONSE_CHARS = 1000


def normalize_surface(text: str) -> str:
    """NFC, whitespace collapse, casefold, dotted-I fold, terminal punctuation.

    Other diacritics and dotless-i are preserved. No transliteration, stemming,
    semantic judge or arbitrary answer extraction is performed.
    """
    text = unicodedata.normalize("NFC", text)
    text = " ".join(text.split()).casefold().replace("i\u0307", "i")
    return unicodedata.normalize("NFC", text).rstrip(".!?").strip()


def compile_aliases(objects: Mapping[str, Sequence[str]]) -> dict[str, str]:
    if not objects:
        raise ValueError("An explicit relation-scoped registry is required")
    aliases: dict[str, str] = {}
    for object_id, surfaces in objects.items():
        if not object_id or isinstance(surfaces, str) or not surfaces:
            raise ValueError("Each object needs a nonempty list of surfaces")
        for surface in surfaces:
            normalized = normalize_surface(surface)
            if not normalized:
                raise ValueError("Empty alias is forbidden")
            if normalized in aliases and aliases[normalized] != object_id:
                raise ValueError(f"Normalized alias collision: {normalized!r}")
            aliases[normalized] = object_id
    return aliases


@dataclass(frozen=True)
class AnswerVerdict:
    status: str
    correct: bool
    object_id: str | None
    normalized_response: str


def assess_answer(response: str, gold_object_id: str, aliases: Mapping[str, str]) -> AnswerVerdict:
    """Score a saved response under a fixed complete-surface policy.

    One leading Answer:/Cevap: wrapper is allowed. Multiple objects are a
    diagnostic ambiguity, never correct. Unknown/prose/refusal responses
    remain unparseable rather than silently becoming a model fact error.
    """
    if gold_object_id not in aliases.values():
        raise ValueError("Gold object is absent from the scoped registry")
    if not response.strip():
        return AnswerVerdict("empty", False, None, "")
    if len(response) > MAX_RESPONSE_CHARS:
        return AnswerVerdict("too_long", False, None, "")
    normalized = normalize_surface(response)
    for wrapper in ("answer:", "cevap:"):
        if normalized.startswith(wrapper):
            normalized = normalize_surface(normalized[len(wrapper):])
            break
    if normalized in aliases:
        object_id = aliases[normalized]
        return AnswerVerdict("correct" if object_id == gold_object_id else "wrong_object",
                             object_id == gold_object_id, object_id, normalized)
    mentioned = {object_id for surface, object_id in aliases.items()
                 if re.search(r"(?<!\w)" + re.escape(surface) + r"(?!\w)", normalized)}
    status = "multiple_objects" if len(mentioned) > 1 else "unparseable"
    return AnswerVerdict(status, False, None, normalized)
