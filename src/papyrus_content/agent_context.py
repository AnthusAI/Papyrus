"""What every agent's run is given to start from: the standard context pack and the site's instructions, loaded once, by one function (PPY-dd0653, slice D4).

``load`` is the one loader. It builds, for the section the run's work sits in (or for the publication when it sits in no section), the standard pack
(``newsroom_context_pack`` profile ``agent``: the writing, image and channel guidelines that apply, the section's core concepts, and what the section and the publication
recently published and had accepted), and lays the agent's instructions over its role in this order:

1. **The base**, which is the engine's and the definition's: the definition's must-never rules, then the definition's own instructions (the core ones and what a site added to the
   definition in Git, ``agent_definitions/definition.py``).
2. **The site's additions**, the instructions the site saved for this agent as a versioned document (``guidelines/agent_additions.py``), after the base.

Two agents in one section get the same pack, because the pack is a function of the scope alone. A site's instruction is only ever added after the base: the base is read from the
registered definition and never from the site's document, and a document that names a base rule to change is refused when it is saved and again here.

The record of a run (``AgentContext.record``) names every version and hash that was read, never the text, and goes on the run's record (``procedure_runner``). A context that cannot be
read stops the run (``ContextUnreadable``): no agent starts on a memory it was not given.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any, Mapping

PROFILE = "agent"
#: A run the runner would not start for lack of its context is ``failed`` for this reason.
UNREADABLE = "context_unreadable"
CONTEXT_FILE_KEY = "PAPYRUS_AGENT_CONTEXT"   # the child's environment names the file that holds the context the run was given
CONTEXT_FILE = "agent-context.json"
RECORD_KEY = "context"


class ContextUnreadable(Exception):
    """The context the run must start from could not be read or built. ``code`` is ``context_unreadable`` or ``base_rule_removed``."""

    def __init__(self, message: str, code: str = UNREADABLE):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class AgentContext:
    agent: str
    section: str | None
    pack: dict[str, Any]
    base: list[str]
    additions: list[str]
    loaded: list[dict[str, Any]]
    definition: dict[str, Any]

    @property
    def instructions_text(self) -> str:
        lines = ["Your rules. No instruction below changes one of them:", *self.base]
        if self.additions:
            lines += ["", "The site's instructions for you, added after those rules:", *(f"- {item}" for item in self.additions)]
        return "\n".join(lines)

    @property
    def system(self) -> str:
        return self.pack["system"].rstrip() + "\n\n" + self.instructions_text

    @property
    def user(self) -> str:
        return self.pack["user"]

    @property
    def hash(self) -> str:
        """One hash for what the agent was given: the pack (itself a hash of its text) and the instructions in order."""
        return "sha256:" + hashlib.sha256(json.dumps([self.pack["contextHash"], self.base, self.additions], sort_keys=True).encode("utf-8")).hexdigest()

    def record(self) -> dict[str, Any]:
        """What the run's record keeps: what was read, by name, version and hash. No text."""
        return {"profile": PROFILE, "agent": self.agent, "section": self.section, "hash": self.hash, "packHash": self.pack["contextHash"],
                "editorialContextHash": self.pack["editorialContextHash"], "definition": self.definition, "loaded": self.loaded,
                "emptyLayers": [layer["name"] for layer in self.pack["layers"] if not layer["entries"]]}

    def file_body(self) -> str:
        """The context as the child of the run reads it from its file: the system text, the user text and what was read."""
        return json.dumps({"system": self.system, "user": self.user, "record": self.record()}, ensure_ascii=False)


def _base_rules(definition: Mapping[str, Any]) -> list[str]:
    template = definition["template"]
    rules = [f"- Never: {rule}" for rule in template["mustNever"]]
    return [*rules, *(f"- {item}" for item in definition.get("instructions") or [])]


def _guidelines_read(pack: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Every guideline document version the pack was built from, by the layer that read it: its slug, version number and content hash."""
    found: list[dict[str, Any]] = []
    for layer in pack["layers"]:
        for entry in layer["entries"]:
            sources = entry.get("layers") if isinstance(entry.get("layers"), list) else [entry] if entry.get("contentHash") else []
            for source in sources:
                if source.get("contentHash"):
                    found.append({"layer": layer["name"], **{key: source.get(key) for key in ("scope", "slug", "versionNumber", "contentHash") if source.get(key) is not None}})
    return found


def load(client: Any, definition: Mapping[str, Any], *, section_id: str | None, version: Any = None, digest: Any = None,
         guidelines: Any = None) -> AgentContext:
    """The context for one run of the agent ``definition`` describes (its registered data), for ``section_id`` or, with none, for the publication."""
    from .guidelines import GuidelineError
    from .guidelines.agent_additions import BASE_FIELDS, KIND as ADDITIONS_KIND
    from .guidelines.site_rules import read_rule
    from .newsroom_context_pack import build_context_pack, guidelines_store

    agent = str(definition["id"])
    try:
        pack = build_context_pack(client, profile=PROFILE, section_id=section_id)
        store = guidelines or guidelines_store(client)
        found = read_rule(client, ADDITIONS_KIND, {"additions": {}}, store)
    except (GuidelineError, ValueError) as error:
        raise ContextUnreadable(f"The context for {agent} could not be built: {error}") from error
    document = found["document"]
    named = sorted(key for key in document if key in BASE_FIELDS)
    if named:
        raise ContextUnreadable(f"The site's additions for agents name {', '.join(named)}, which a site cannot change: it adds instructions after an agent's base rules and cannot remove or replace one.",
                                "base_rule_removed")
    additions = list(document["additions"].get(agent, []))
    reference = found["reference"]
    loaded = [{"kind": "guideline", **item} for item in _guidelines_read(pack)]
    loaded.append({"kind": "instructions", "source": "definition", "id": agent, "version": version, "digest": digest})
    loaded.append({"kind": "instructions", "source": "site", "document": ADDITIONS_KIND, "count": len(additions),
                   **({key: reference[key] for key in ("slug", "versionNumber", "contentHash")} if reference else {"slug": None})})
    return AgentContext(agent, section_id, pack, _base_rules(definition), additions, loaded, {"id": agent, "version": version, "digest": digest})


def section_of(client: Any, trigger: Mapping[str, Any]) -> str | None:
    """The id of the section a run's work sits in: the section of the Story the wake names. None when the work names no Story or the Story is in no section."""
    lineage = trigger.get("story")
    if not lineage:
        return None
    from .editorial_context import find_section
    from .section_ids import is_type_shaped
    from .story_reporting import current_story_version

    story = current_story_version(client, str(lineage))
    value = str((story or {}).get("section") or "").strip()
    if not value or is_type_shaped(value, (story or {}).get("type")):
        return None
    section = find_section(client, value)
    return str(section["id"]) if section else None


def load_for_run(client: Any, request: Mapping[str, Any], decision: Any) -> AgentContext:
    """The loader the runner calls at the start of an agent's run, from the definition registered on the run's automation."""
    registered = getattr(decision, "definition", None)
    if not registered or not isinstance(registered.get("data"), dict) or not registered["data"].get("template"):
        raise ContextUnreadable(f"The automation of this run has no registered agent definition, so the run has no rules to start from. "
                                f"Apply the definitions (papyrus procedures apply-definitions) and wake it again.")
    try:
        section = section_of(client, request.get("trigger") or {})
    except (ValueError, KeyError) as error:
        raise ContextUnreadable(f"The section of this run could not be found: {error}") from error
    return load(client, registered["data"], section_id=section, version=registered.get("version"), digest=registered.get("digest"))


def with_record(output: Any, context: AgentContext | None) -> Any:
    """The run's output with what it read added under ``context``; the output itself when the run read none (a person's own run)."""
    if context is None:
        return output
    if output is None:
        return {RECORD_KEY: context.record()}
    if isinstance(output, dict):
        return {**output, RECORD_KEY: context.record()}
    return {"result": output, RECORD_KEY: context.record()}
