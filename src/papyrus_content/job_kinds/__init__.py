"""The kinds of job a person may start through the staff door (``door_ops/jobs.py``) and the runner may run (``job_kinds/runner.py``).

One file for each work item holds its kinds in a tuple named ``KINDS`` and is found by being in this package. The door and the runner read this one registry: the door to check a
start, the runner to check it again and to build the call itself. What a job runs, whether it is paid, what is set aside for it and where it stops come from here and never from
a caller, so every default is the strict one.
"""
from __future__ import annotations

import importlib
import pkgutil
import re
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Callable, Mapping

from ..door_ops.door import ADMIN, PERSON, ROLE_RANK, DoorCaller, DoorRefusal, TextField, checked_fields
from ..spend_estimates import ESTIMATED_USD

JOB_KEY_PREFIX = "job:"
KIND_KEY = re.compile(r"[a-z0-9-]{3,32}")
COMMAND = re.compile(r"papyrus_content(\.[A-Za-z0-9_]+)+:[a-z_][a-z0-9_]*")
RUNNER = "runner"
KNOWLEDGE_PIPELINE = "knowledge_pipeline"
HOSTS = (RUNNER, KNOWLEDGE_PIPELINE)
LONGEST_RUNNER_SECONDS = 840
MOST_STARTS_PER_HOUR = 19
FRAME_MODULES = ("records", "runner", "child", "meter", "pipeline", "fakes")
INPUT_NAMES_A_CALLER_NEVER_SETS = re.compile(
    r"(publication|tenant|site|endpoint|bucket|origin|url|keyparameter|apikey|dryrun|apply|model|limit|cost|cap|budget|estimate|paid|timeout|command|startedby|requestedby|actorlabel|trigger|wake|facts)", re.IGNORECASE)


class JobDeclarationError(ValueError):
    """A kind declares something the frame cannot accept."""


@dataclass(frozen=True)
class JobKind:
    key: str
    version: int
    summary: str
    command: str
    input_rule: Mapping[str, TextField] = field(default_factory=dict)
    least_role: str = ADMIN
    person_only: bool = False
    paid: bool = True
    estimate: str = ""
    cap_usd: Decimal | None = None
    host: str = RUNNER
    timeout_seconds: int = LONGEST_RUNNER_SECONDS
    longest_seconds: int = 0
    safe_to_repeat: bool = False
    starts_paid_runs: bool = False
    starts_per_hour: int = 10
    precheck: Callable[[Any, Mapping[str, str]], dict[str, Any]] | None = None

    def __post_init__(self) -> None:
        for wrong, why in (
            (not KIND_KEY.fullmatch(self.key), "a key is 3 to 32 lower-case letters, digits and hyphens"),
            (isinstance(self.version, bool) or not isinstance(self.version, int) or self.version < 1, "a version is a whole number from 1"),
            (not self.summary.strip(), "a kind says in a sentence what it does"),
            (not COMMAND.fullmatch(self.command), "a command is module:function in this package"),
            (self.least_role not in ROLE_RANK, f"the least role is one of {', '.join(ROLE_RANK)}"),
            (self.paid and self.estimate not in ESTIMATED_USD, "a paid kind names its estimate in spend_estimates.ESTIMATED_USD"),
            (not self.paid and (self.estimate or self.cap_usd is not None), "a free kind has no estimate and no cap"),
            (self.paid and self.estimate in ESTIMATED_USD and self.cap_usd is not None and not 0 < self.cap_usd <= ESTIMATED_USD[self.estimate], "the cap is more than nothing and at most the estimate"),
            (self.host not in HOSTS, f"the host is one of {', '.join(HOSTS)}"),
            (not 1 <= self.timeout_seconds <= LONGEST_RUNNER_SECONDS, f"the time limit is at most {LONGEST_RUNNER_SECONDS} seconds"),
            ((self.host == KNOWLEDGE_PIPELINE) != (self.longest_seconds > 0), "a kind that hands its work to the pipeline, and no other, says how long that may take"),
            (not 1 <= self.starts_per_hour <= MOST_STARTS_PER_HOUR, f"a kind starts at most {MOST_STARTS_PER_HOUR} times an hour"),
        ):
            if wrong:
                raise JobDeclarationError(f"{self.key}: {why}.")
        named = [name for name in self.input_rule if INPUT_NAMES_A_CALLER_NEVER_SETS.search(name)]
        if named:
            raise JobDeclarationError(f"{self.key}: {', '.join(named)} is never a caller's to give.")
        open_text = [name for name, rule in self.input_rule.items() if not rule.pattern]
        if open_text:
            raise JobDeclarationError(f"{self.key}: {', '.join(open_text)} needs the pattern its whole text matches.")

    @property
    def procedure_key(self) -> str:
        return f"{JOB_KEY_PREFIX}{self.key}"

    @property
    def version_id(self) -> str:
        return f"{self.procedure_key}@{self.version}"

    @property
    def estimate_usd(self) -> Decimal:
        return ESTIMATED_USD[self.estimate] if self.paid else Decimal("0")

    @property
    def cost_cap_usd(self) -> Decimal:
        return self.cap_usd if self.cap_usd is not None else self.estimate_usd


def is_job_key(procedure_key: Any) -> bool:
    return str(procedure_key or "").strip().lower().startswith(JOB_KEY_PREFIX)


def kind_module_names() -> list[str]:
    return sorted(found.name for found in pkgutil.iter_modules(__path__) if found.name not in FRAME_MODULES and not found.name.endswith("_test"))


def discovered_kinds() -> dict[str, JobKind]:
    kinds: dict[str, JobKind] = {}
    for module_name in kind_module_names():
        for kind in importlib.import_module(f"{__name__}.{module_name}").KINDS:
            if kind.key in kinds:
                raise JobDeclarationError(f"Two job kinds are named {kind.key!r}.")
            kinds[kind.key] = kind
    return kinds


def command_of(kind: JobKind) -> Callable[..., dict[str, Any]]:
    module_name, _, function_name = kind.command.partition(":")
    return getattr(importlib.import_module(module_name), function_name)


def require_caller_of_kind(kind: JobKind, caller: DoorCaller) -> None:
    """The door's rules about who may ask, with the kind's own role. The door applies them to the token, and the runner again to the caller its wake names."""
    if ROLE_RANK.get(caller.role, 0) < ROLE_RANK[kind.least_role]:
        raise DoorRefusal("not_authorized", f"The job {kind.key} is for the site's {kind.least_role} group. Ask an {kind.least_role} to run it.")
    if caller.actor_kind == PERSON:
        return
    if kind.person_only:
        raise DoorRefusal("person_required", f"The job {kind.key} can be started or canceled only by a person, not by an agent.")
    if kind.least_role == ADMIN and not (caller.on_instruction_of and caller.quote):
        raise DoorRefusal("invalid_input", f"The job {kind.key} is an admin's, so an agent says whose instruction it followed and quotes it: give onInstructionOf and quote.")


def checked_kind_input(kind: JobKind, raw: Any) -> dict[str, str]:
    return checked_fields(f"The job {kind.key}", kind.input_rule, raw)
