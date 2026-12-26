"""The three kinds of model call of a translation run: translate, judge and the translator's turns of the agent loop (PPY-843a7c, PPY-ca4f1e).

One client, the OpenAI Responses API, for all three: the bilingual judge has to be a Python callable (Humanus builds the judge's prompt and checks
its answer but never calls a model), and the translator's draft and its turns share the run's stored stages and its cost record, so every model
call of a run is made and priced in one place. The draft and the judge answer in structured output; a turn of the agent loop is a tool-calling
call: the model is given the conversation so far (our own transcript, the Responses API's own item shapes, nothing stored on the service) and the
five tools of ``engine`` (check, check_document, revise, dismiss, done), and answers with the tool calls it makes. The model is GPT-6 Luna, the house model for general tasks. The key is the
``OPENAI_API_KEY`` of the process (the procedure runner sets it from the publication's Amplify secret); it is never logged or returned.

Each call's usage goes to :mod:`papyrus_content.model_usage`, so the procedure runner prices the run like any other (``model_cost``). Nothing here
retries a refused or failed call on another model: a call that cannot be made fails the run, which resumes from its stored stages next time.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Protocol

from ..model_cost import estimate_cost
from ..model_defaults import HOUSE_LLM_MODEL

MODEL = HOUSE_LLM_MODEL
RESPONSES_URL = "https://api.openai.com/v1/responses"
REQUEST_TIMEOUT_SECONDS = 300
PROMPT_VERSION = "localize-prompts-6"
TRANSIENT_STATUSES = frozenset({429, 500, 502, 503, 504})

Transport = Callable[[dict[str, Any]], dict[str, Any]]


class ModelUnavailable(RuntimeError):
    """A model call could not be made (no key, the service refused or could not be reached). The run fails with this reason."""


class StructuredOutputMissing(RuntimeError):
    """The model answered without the structured output it was asked for."""


@dataclass
class Spend:
    """Every model call of a run: what it was for and its usage, priced from the Papyrus price table."""

    calls: list[dict[str, Any]] = field(default_factory=list)

    def add(self, purpose: str, model: str, usage: Mapping[str, Any]) -> dict[str, Any]:
        call = {"agent": purpose, "model": model, "provider": "openai", "promptTokens": int(usage.get("input_tokens") or 0),
                "completionTokens": int(usage.get("output_tokens") or 0),
                "cachedTokens": int((usage.get("input_tokens_details") or {}).get("cached_tokens") or 0)}
        self.calls.append(call)
        from .. import model_usage

        model_usage.record(call)
        return call

    @property
    def cost_usd(self) -> float:
        return float(estimate_cost(self.calls)["costUsd"] or 0.0)

    def by_purpose(self) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        for purpose in sorted({call["agent"] for call in self.calls}):
            calls = [call for call in self.calls if call["agent"] == purpose]
            out[purpose] = {"calls": len(calls), "promptTokens": sum(c["promptTokens"] for c in calls),
                            "completionTokens": sum(c["completionTokens"] for c in calls), "costUsd": round(float(estimate_cost(calls)["costUsd"] or 0.0), 6)}
        return out


class LocalizeModels(Protocol):
    model: str

    def translate(self, request: dict[str, Any]) -> dict[str, Any]: ...

    def agent_turn(self, request: dict[str, Any]) -> dict[str, Any]:
        """One turn of the translator's agent loop. ``request`` holds ``languages``, ``registerNotes`` and ``input`` (the transcript so far as
        Responses API items). Answers ``{"calls": [{"callId", "name", "arguments"}], "text": ...}``: the tool calls the model made, in order;
        ``arguments`` is a dict, or None when the model's arguments were not valid JSON."""

    def judge(self, prompt: Mapping[str, Any]) -> Mapping[str, Any]: ...


BLOCKS_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["blocks"],
    "properties": {"blocks": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["id", "text"],
        "properties": {"id": {"type": "string"}, "text": {"type": "string"}}}}},
}

_RULES = """Rules for the text of a block:
- Keep every placeholder such as ⟦3⟧ exactly once, where its content belongs in the sentence. Placeholders stand for links, URLs, citations,
  code and fixed attributes; never translate, drop, repeat or invent one. Write only the placeholder, never the text it stands for, beside it or
  anywhere else.
- A link is a bracketed text followed at once by its placeholder: [translated link text]⟦3⟧, with nothing between the closing bracket and the
  placeholder (no space, no parenthesis, no punctuation). Translate the words inside the brackets; keep the brackets and the placeholder.
- Keep the Markus structure of each block: heading marks, list marks, quote marks, emphasis marks (** and *), directive names and attribute
  names. Translate only the reader-facing text, including the alt, caption and title attribute values.
- Keep the source block's line structure: a single newline inside a paragraph stays a single newline (never turn it into a blank line, which would make
  a new paragraph), and a blank line stays a blank line. Do not add or remove a paragraph.
- After a closing emphasis mark, keep a space or move the punctuation outside the emphasis, so the emphasis still renders.
- Do not add, drop, soften, strengthen or reorder claims. Keep every hedge (may, reportedly, about) at the same strength and every attribution
  (X says, according to) attached to the same speaker.
- Every number, date, amount and unit keeps its value, written the target language's way.
- Names of people, organisations and products stay as written unless the glossary gives an approved form. Use the glossary's approved forms.
- Translate quotations faithfully inside the target language's quotation marks; never polish a quotation.
- Write natural {target_name} as a news editor in that language would, restructuring sentences that would read as a calque.
{register}"""

TRANSLATE_SYSTEM = """You translate one news Story, block by block, from {source_name} ({source}) into {target_name} ({target}).

Input: JSON with the blocks to translate (id, kind, text), neighbouring blocks for context only, the glossary entries that occur in the blocks,
and the language's register notes. Reply with every block to translate, by id, and its translation.

A block with a `problem` was refused once already: `previousTranslation` is what you wrote (placeholders shown as they stand), and `problem` says what
was wrong with it. Translate the block again and correct exactly that.

Block kinds: title and deck are the headline and the dek; field:blurb is the one-sentence summary shown in listings and on social cards; field:imageAlt is the
cover picture's alt text for people who cannot see it. Translate each as plain text of the same kind and length; the rest are the body's blocks.

""" + _RULES

AGENT_SYSTEM = """You are the translator and the editor of one news Story's translation from {source_name} ({source}) into {target_name} ({target}). You have drafted
it. Now you work on it against the checks, as long as it needs, and you decide when it is finished. Nobody else will fix it: nobody who can read
{target_name} reviews it, so the translation is as good as you leave it.

Each turn you call one or more tools; their results are your next observation. The first message holds your draft of each block next to its
English, the findings the checks already made, the glossary entries that occur, and the places where a person's earlier wording was replaced
because its English changed. Blocks are identified by their id. Placeholders such as ⟦3⟧ stand for links, URLs, citations, code and fixed
attributes that code keeps exactly; you never see or write them.

Tools:
- check(blocks): the findings of the deterministic checks (numbers, dates, links, structure, glossary, names, untranslated words, emphasis) and
  of the bilingual judge on the named blocks (an empty list names every block). Each finding has an id, its rule, its severity and a message.
- check_document(): the checks that need the whole text: structure, links, citations, code and figure or image directives against the English.
- revise(block, text): replaces the text of one block with your new text for the whole block. Code then applies the repairs that are certain
  (typography, emphasis that would not render, approved glossary forms).
- dismiss(finding, reason): you judge the finding wrong for this text and say why, specifically (for example "House there is the legislative
  body, an ordinary word in a heading" or "150 万 is 1.5 million"). The dismissal and its reason are recorded. Dismiss only what is wrong;
  fix what is right.
- done(summary): you judge the translation finished. Code checks everything once more. Any finding you neither fixed nor dismissed comes back
  to you as your next observation and you go on.

The checks are rules and a judge. They are often right and sometimes wrong. Read each finding against the English and your wording. A finding
marked mustFix is about what the translation must keep as the English has it (a link target, an image or figure directive, a fixed attribute,
the blocks' structure); it cannot be dismissed, only fixed. Work on every block that has a finding that matters, then check again, and call done
when you are satisfied, not before.

""" + _RULES

AGENT_TOOLS = [
    {"type": "function", "name": "check", "strict": True,
     "description": "Run the checks and the bilingual judge on the named blocks and return their findings. An empty list names every block.",
     "parameters": {"type": "object", "additionalProperties": False, "required": ["blocks"],
                    "properties": {"blocks": {"type": "array", "items": {"type": "string"}, "description": "Block ids; an empty list means every block."}}}},
    {"type": "function", "name": "check_document", "strict": True,
     "description": "Check the whole translated text against the English: structure, links, citations, code and image or figure directives.",
     "parameters": {"type": "object", "additionalProperties": False, "required": [], "properties": {}}},
    {"type": "function", "name": "revise", "strict": True,
     "description": "Replace the text of one block with a new text for the whole block, keeping every placeholder exactly once.",
     "parameters": {"type": "object", "additionalProperties": False, "required": ["block", "text"],
                    "properties": {"block": {"type": "string", "description": "The block's id."}, "text": {"type": "string", "description": "The new text of the whole block."}}}},
    {"type": "function", "name": "dismiss", "strict": True,
     "description": "Judge a finding wrong for this text and say why. The reason is recorded. Findings marked mustFix cannot be dismissed.",
     "parameters": {"type": "object", "additionalProperties": False, "required": ["finding", "reason"],
                    "properties": {"finding": {"type": "string", "description": "The finding's id."}, "reason": {"type": "string", "description": "Why the finding is wrong for this text."}}}},
    {"type": "function", "name": "done", "strict": True,
     "description": "Declare the translation finished. Everything is checked once more; what is neither fixed nor dismissed comes back to you.",
     "parameters": {"type": "object", "additionalProperties": False, "required": ["summary"],
                    "properties": {"summary": {"type": "string", "description": "One or two sentences on what you changed, what you dismissed and why."}}}},
]


def _register(notes: list[str]) -> str:
    return ("Register and conventions for this language:\n" + "\n".join(f"- {note}" for note in notes)) if notes else ""


class ResponsesModels:
    """GPT-6 Luna through the Responses API. ``transport`` is replaceable (tests pass a scripted fake; nothing in a test reaches the network)."""

    def __init__(self, spend: Spend, *, transport: Transport | None = None, model: str = MODEL, api_key: str | None = None, request_timeout_seconds: int = REQUEST_TIMEOUT_SECONDS):
        self.model = model
        self.spend = spend
        self._transport = transport or _openai_transport(api_key if api_key is not None else os.environ.get("OPENAI_API_KEY", ""), request_timeout_seconds)

    def _structured(self, purpose: str, system: str, user: str, schema: Mapping[str, Any], name: str) -> dict[str, Any]:
        payload = {"model": self.model, "instructions": system, "input": user, "store": False,
                   "text": {"format": {"type": "json_schema", "name": name, "strict": True, "schema": dict(schema)}}}
        body = self._transport(payload)
        self.spend.add(purpose, str(body.get("model") or self.model), body.get("usage") or {})
        text = _output_text(body)
        if not text:
            raise StructuredOutputMissing(f"the {purpose} model answered without structured output (status {body.get('status')})")
        try:
            return json.loads(text)
        except ValueError as error:
            raise StructuredOutputMissing(f"the {purpose} model's answer is not JSON: {error}") from error

    def translate(self, request: dict[str, Any]) -> dict[str, Any]:
        system = TRANSLATE_SYSTEM.format(register=_register(request.get("registerNotes") or []), **request["languages"])
        return self._structured("translate", system, json.dumps(_without(request, "languages", "registerNotes"), ensure_ascii=False), BLOCKS_SCHEMA, "translation")

    def agent_turn(self, request: dict[str, Any]) -> dict[str, Any]:
        system = AGENT_SYSTEM.format(register=_register(request.get("registerNotes") or []), **request["languages"])
        payload = {"model": self.model, "instructions": system, "input": request["input"], "tools": AGENT_TOOLS, "tool_choice": "required", "store": False}
        body = self._transport(payload)
        self.spend.add("agent", str(body.get("model") or self.model), body.get("usage") or {})
        calls = []
        for item in body.get("output") or []:
            if item.get("type") != "function_call":
                continue
            try:
                arguments = json.loads(item.get("arguments") or "{}")
            except ValueError:
                arguments = None
            calls.append({"callId": item.get("call_id"), "name": item.get("name"), "arguments": arguments if isinstance(arguments, dict) else None,
                          "raw": item.get("arguments") if arguments is None else None})
        return {"calls": calls, "text": _output_text(body)}

    def judge(self, prompt: Mapping[str, Any]) -> Mapping[str, Any]:
        return self._structured("judge", prompt["system"], prompt["user"], _strict(prompt["responseSchema"]), "faithfulness_issues")


def _without(request: dict[str, Any], *keys: str) -> dict[str, Any]:
    return {key: value for key, value in request.items() if key not in keys}


def _strict(schema: Mapping[str, Any]) -> dict[str, Any]:
    """A JSON Schema the Responses API's strict mode accepts: every object closed and every property required (Humanus's judge schema already is,
    except for descriptions and length bounds, which strict mode ignores or refuses)."""
    if isinstance(schema, Mapping):
        out = {key: _strict(value) for key, value in schema.items() if key not in ("minLength", "default")}
        if out.get("type") == "object" and "properties" in out:
            out["required"] = list(out["properties"])
            out["additionalProperties"] = False
        return out
    if isinstance(schema, list):
        return [_strict(item) for item in schema]
    return schema


def _output_text(body: Mapping[str, Any]) -> str | None:
    if isinstance(body.get("output_text"), str):
        return body["output_text"]
    for message in body.get("output") or []:
        for part in message.get("content") or []:
            if part.get("type") in ("output_text", "text") and isinstance(part.get("text"), str):
                return part["text"]
    return None


def _openai_transport(api_key: str, request_timeout_seconds: int = REQUEST_TIMEOUT_SECONDS) -> Transport:
    def send(payload: dict[str, Any]) -> dict[str, Any]:
        if not api_key:
            raise ModelUnavailable("OPENAI_API_KEY is not set in this process, so no model can be called")
        data = json.dumps(payload).encode("utf-8")
        for attempt in (1, 2):   # one more try on a transient answer, as the other Papyrus model clients do (ideas/synthesis.py)
            request = urllib.request.Request(RESPONSES_URL, data=data, method="POST",
                                             headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"})
            try:
                with urllib.request.urlopen(request, timeout=request_timeout_seconds) as response:  # noqa: S310 - fixed https URL
                    return json.loads(response.read().decode("utf-8"))
            except urllib.error.HTTPError as error:
                detail = error.read().decode("utf-8", errors="replace")[:300]
                if error.code not in TRANSIENT_STATUSES or attempt == 2:
                    raise ModelUnavailable(f"the model service answered {error.code}: {detail}") from None
            except (urllib.error.URLError, TimeoutError, OSError) as error:
                if attempt == 2:
                    raise ModelUnavailable(f"the model service could not be reached ({type(error).__name__})") from None
            time.sleep(3)
        raise ModelUnavailable("the model service could not be reached")

    return send
