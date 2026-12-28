"""A rubric written by a model from a site's own texts, in plain classification criteria, and never a copy of them.

Papyrus reads the site's mission, policies and section guidance, has a model write one rubric from them, checks that nothing of the source
wording or any newsroom vocabulary came through, stores the result against a fingerprint of the sources, and sends Cyclotron only that rubric.
The model is asked again only when the source texts change, so the preview, the send and the request id all use the same saved text.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Callable, Mapping, Sequence
from .model_defaults import HOUSE_LLM_MODEL

RESPONSIBILITY = "cyclotron_rubric"
MODEL = HOUSE_LLM_MODEL
RESPONSES_URL = "https://api.openai.com/v1/responses"
MAXIMUM_OUTPUT_TOKENS = 3000
MAXIMUM_SOURCE_CHARACTERS = 60_000
SHARED_RUN_WORDS = 8
SHARED_SENTENCE_MINIMUM_WORDS = 5
FORBIDDEN_RUBRIC_WORDS = ("policy", "policies", "mission", "publication", "publications", "newsroom", "editor", "editors", "editorial", "papyrus")
ROW_PREFIX = "RUBRICTEXT#"

INSTRUCTIONS = """You write a rubric for a classifier that decides, for one item at a time, whether the item is relevant or not relevant.
You are given background texts that describe what is wanted. Turn their meaning into plain criteria: one short list of what makes an item relevant and one short list of what makes it not relevant, plus a short list for each named category.
Write only about the item itself: its subject, its kind, its quality. Use your own words and never copy a sentence or a run of words from the background texts.
Do not mention the background texts, publications, editors, editorial work, newsrooms, missions, policies or any organisation that holds the texts. Use plain text, at most 4000 characters."""


class RubricNotWritten(Exception):
    """The rubric could not be written, or was refused; the message says why and nothing was stored or sent.
    ``refused`` marks an answer the checks rejected (a property of these source texts, not a passing failure); ``usage`` is what the calls made so far cost."""

    def __init__(self, message: str, *, refused: bool = False, usage: Mapping[str, Any] | None = None):
        super().__init__(message)
        self.refused, self.usage = refused, usage


class RubricNeedsWriting(RubricNotWritten):
    """No saved rubric matches the site's current texts, and this caller may not start a model call."""


class RubricBeingWritten(RubricNotWritten):
    """Another request is already writing this rubric, so no second paid write starts."""


def sources_bundle(doctrine: Sequence[Mapping[str, Any]], sections: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """The site's texts as the writer sees them, empty when the site has no mission or policy."""
    def lines_of(kind: str) -> list[str]:
        return [line.strip() for entry in doctrine if entry.get("kind") == kind for line in (entry.get("body") or []) if isinstance(line, str) and line.strip()]
    purpose, rules = lines_of("mission"), lines_of("policy")
    if not purpose and not rules:
        return {}
    categories = [{key: str(section.get(field) or "").strip() for key, field in (("name", "title"), ("purpose", "editorialMission"), ("rules", "editorialPolicy"),
                                                                                ("guidance", "assignmentGuidance"), ("rejectWhen", "killCriteria")) if str(section.get(field) or "").strip()}
                  for section in sections if section.get("editorialMission") and section.get("editorialPolicy")]
    return {"purpose": purpose, "rules": rules, **({"categories": categories} if categories else {})}


def sources_fingerprint(bundle: Mapping[str, Any]) -> str:
    return hashlib.sha256(json.dumps(bundle, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def request_payload(bundle: Mapping[str, Any], refused_attempt: str | None = None) -> dict[str, Any]:
    model_input: dict[str, Any] = {"texts": bundle} if refused_attempt else dict(bundle)
    if refused_attempt:
        model_input["yourLastAnswerWasRefused"] = refused_attempt
    return {"model": MODEL, "instructions": INSTRUCTIONS, "input": json.dumps(model_input, ensure_ascii=False, separators=(",", ":")),
            "max_output_tokens": MAXIMUM_OUTPUT_TOKENS, "store": False}


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def _source_strings(node: Any) -> list[str]:
    if isinstance(node, str):
        return [node]
    if isinstance(node, Mapping):
        return [text for value in node.values() for text in _source_strings(value)]
    if isinstance(node, (list, tuple)):
        return [text for value in node for text in _source_strings(value)]
    return []


def copied_from_sources(rubric: str, bundle: Mapping[str, Any]) -> list[str]:
    """Wording of the sources found in the rubric: any run of eight words, and any whole source sentence of five or more words."""
    rubric_words = _words(rubric)
    rubric_runs = {" ".join(rubric_words[at:at + SHARED_RUN_WORDS]) for at in range(len(rubric_words) - SHARED_RUN_WORDS + 1)}
    rubric_joined = " ".join(rubric_words)
    found = []
    for text in _source_strings(bundle):
        words = _words(text)
        found += [" ".join(words[at:at + SHARED_RUN_WORDS]) for at in range(len(words) - SHARED_RUN_WORDS + 1) if " ".join(words[at:at + SHARED_RUN_WORDS]) in rubric_runs]
        for sentence in re.split(r"(?<=[.!?])\s+|\n+", text):
            sentence_words = _words(sentence)
            if len(sentence_words) >= SHARED_SENTENCE_MINIMUM_WORDS and f" {' '.join(sentence_words)} " in f" {rubric_joined} ":
                found.append(" ".join(sentence_words))
    return sorted(set(found))


def forbidden_words_in(rubric: str) -> list[str]:
    return sorted({word for word in _words(rubric) if word in FORBIDDEN_RUBRIC_WORDS})


def checked_rubric(rubric: str, bundle: Mapping[str, Any]) -> str:
    text = rubric.strip()
    if not text:
        raise RubricNotWritten("the model wrote no rubric", refused=True)
    if forbidden_words_in(text):
        raise RubricNotWritten(f"the written rubric uses newsroom words ({', '.join(forbidden_words_in(text))}), so it was not stored or sent", refused=True)
    if copied_from_sources(text, bundle):
        raise RubricNotWritten("the written rubric repeats wording of the site's own texts, so it was not stored or sent", refused=True)
    return text


def what_was_wrong_with(text: str, bundle: Mapping[str, Any]) -> str:
    words, copied = forbidden_words_in(text), copied_from_sources(text, bundle)
    return "; ".join(part for part in (f"it used the words {', '.join(words)}" if words else "", f"it repeated these phrases of the texts: {' | '.join(copied[:5])}" if copied else "") if part) or "it was empty"


def write_with_model(bundle: Mapping[str, Any], transport: Callable[[str, dict[str, str], dict[str, Any]], dict[str, Any]]) -> tuple[str, dict[str, Any]]:
    """The checked rubric and the calls' usage (cost, calls) for the spend ledger. An answer the checks refuse gets one retry that says what was wrong; a second refusal stops."""
    from .ideas import synthesis

    if sum(len(text) for text in _source_strings(bundle)) > MAXIMUM_SOURCE_CHARACTERS:
        raise RubricNotWritten(f"the site's texts are longer than {MAXIMUM_SOURCE_CHARACTERS} characters, so no rubric was written")
    cost, priced, calls, refused_attempt = 0.0, True, 0, None
    for attempt in range(2):
        try:
            body = transport(RESPONSES_URL, {"Content-Type": "application/json"}, request_payload(bundle, refused_attempt))
        except synthesis.SynthesisError as error:
            raise RubricNotWritten(str(error), usage=_usage(cost, priced, calls)) from None
        calls += 1
        text = synthesis.response_text(body)
        usage = synthesis.usage_of(body, MODEL)
        cost, priced = cost + (usage.cost_usd or 0.0), priced and usage.cost_usd is not None
        if body.get("status") == "incomplete" or text is None:
            raise RubricNotWritten("the model returned no complete answer", usage=_usage(cost, priced, calls))
        try:
            return checked_rubric(text, bundle), _usage(cost, priced, calls)
        except RubricNotWritten as refusal:
            if attempt:
                raise RubricNotWritten(str(refusal), refused=True, usage=_usage(cost, priced, calls)) from None
            refused_attempt = what_was_wrong_with(text, bundle)
    raise AssertionError("unreachable")


def _usage(cost: float, priced: bool, calls: int) -> dict[str, Any]:
    return {"costUsd": cost if priced else None, "calls": calls, "unpricedCalls": 0 if priced else calls}
