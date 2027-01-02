"""Why a command is not offered on this connection, and what to run instead (epic PPY-439a1a, phase 2, decision 5).

Help is the same reference for everyone. For a command the hosted tools withhold it adds one block, built only from facts the request already holds: the verb, what this server offers
(``hosted_commands``), the caller's role and whether the backend serves several publications. Nothing here reads the backend. The codes are a closed list: a new one is a reviewed change.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from . import hosted_commands as hosted
from .staff_visuals import IMAGE_ROUND_COMMANDS
from .command_registry import OPERATOR_WRITE, SYSTEM_READ, Verb, verb_words

CODES = ("admin_only", "command_line_only", "needs_local_machine", "feature_off", "tenant_backend")

#: The nearest thing the hosted tools run, for a command they never do. Checked at import, as every set of command words is.
INSTEAD = {
    "figures render": "figures check", "figures directive show": "figures check",
    "images pictures create": "images uploads create",
    "guidelines files diff": "guidelines versions diff", "guidelines files save-revision": "guidelines save-revision", "guidelines files export": "guidelines show",
    "guidelines files check": "guidelines drafts check", "guidelines checks run": "guidelines versions check",
    "stories save-revision-from-files": "stories save-revision",
}
verb_words(*INSTEAD, *INSTEAD.values())
#: Commands the hosted tools never run because they call a model or spend with the provider's key, not because they read the caller's files.
CALLS_A_MODEL = verb_words("guidelines checks run", "guidelines rewrites suggest")


@dataclass(frozen=True)
class Withheld:
    code: str
    text: str
    instead: str | None = None

    def words(self) -> str:
        return self.text + (f" Here, use: papyrus {self.instead}" if self.instead else "")

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "text": self.text, **({"instead": f"papyrus {self.instead}"} if self.instead else {})}


def withheld_for(staff: Any) -> Callable[[Verb], Withheld]:
    """The reasons for the caller ``staff`` answers."""
    offered = getattr(staff, "available_commands", frozenset())
    several = bool(getattr(getattr(staff, "client", None), "tenant_id", None)) and not getattr(staff, "single_publication", False)

    def reason(verb: Verb) -> Withheld:
        words = verb.words
        instead = INSTEAD.get(words)
        instead = instead if instead in offered else None
        if verb.lane == OPERATOR_WRITE:
            return Withheld("command_line_only", "It needs the site's AWS credentials: a person runs it on the command line with papyrus --auth iam.", instead)
        if verb.cli_function:
            return Withheld("command_line_only", "It runs on the Papyrus command line only: ask a person, or an agent at a command line signed in with papyrus login.", instead)
        if words in CALLS_A_MODEL:
            return Withheld("command_line_only", "It calls a model with the publication's own key, which this server does not hold: it runs on the Papyrus command line.", instead)
        if words in hosted.HOSTED_UNAVAILABLE_COMMANDS or words in hosted.COMMAND_LINE_ONLY:
            return Withheld("needs_local_machine", "It needs files or a browser on a person's machine: it runs on the Papyrus command line there.", instead)
        if verb.lane == SYSTEM_READ and words in offered:
            return Withheld("admin_only", "It is for the site's admin group, and this sign-in is not in it: ask an admin.", instead)
        if words in IMAGE_ROUND_COMMANDS and not several:
            return Withheld("feature_off", "This site's tools cannot hand pictures to its background runner yet (the wake queue, the runner's key names or the switch are not set up here): a person who runs the site can turn it on.", instead)
        if words in hosted.TENANT_NEVER or (several and words not in hosted.DISCOVERY_COMMANDS | hosted.STORY_DRAFTS and verb.lane != SYSTEM_READ):
            return Withheld("tenant_backend", "This backend can serve several publications, and the records it touches do not say which one they belong to.", instead)
        return Withheld("feature_off", "It is not switched on for this site: a person who runs the site can turn it on.", instead)

    return reason
