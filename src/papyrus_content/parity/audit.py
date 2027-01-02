"""The audit record every parity handler leaves: who ran which verb, on whose instruction, and how it ended.

Before a verb moved, an AWS-lane write was recorded as the operator. A parity handler records the person and, when one ran it, the agent. The record names the
arguments that were given but never their values, because a value can be a body, a secret or a file's content. It goes to every registered sink; the default sink is
the ``papyrus.parity.audit`` log.
"""
from __future__ import annotations

import json
import logging
from contextlib import contextmanager
from typing import Any, Callable, Iterator, Mapping

AUDIT_LOGGER = logging.getLogger("papyrus.parity.audit")

AuditSink = Callable[[dict[str, Any]], None]


def _log_sink(record: dict[str, Any]) -> None:
    AUDIT_LOGGER.info(json.dumps(record, sort_keys=True, default=str))


AUDIT_SINKS: list[AuditSink] = [_log_sink]


def audit_record(principal: Any, *, words: str, role: str, writes: bool, arguments: Mapping[str, Any], outcome: str) -> dict[str, Any]:
    """The record for one call. ``outcome`` is ``done`` or ``refused`` or ``failed``."""
    from ..story_provenance import current_provenance

    provenance = current_provenance() or {}
    is_agent = bool(getattr(principal, "is_agent", False))
    return {
        "words": words,
        "outcome": outcome,
        "writes": writes,
        "person": getattr(principal, "delegated_by", None) or getattr(principal, "subject", ""),
        "actorKind": "agent" if is_agent else "person",
        "agentSubject": getattr(principal, "subject", "") if is_agent else None,
        "agentProduct": provenance.get("agentProduct") if is_agent else None,
        "role": role,
        "onInstructionOf": arguments.get("onInstructionOf"),
        "quote": arguments.get("quote"),
        "argumentNames": sorted(arguments),
    }


def write_audit(principal: Any, *, words: str, role: str, writes: bool, arguments: Mapping[str, Any], outcome: str) -> dict[str, Any]:
    """Build the record and hand it to every sink. A sink that fails is logged and never turns a finished write into a failure."""
    record = audit_record(principal, words=words, role=role, writes=writes, arguments=arguments, outcome=outcome)
    for sink in list(AUDIT_SINKS):
        try:
            sink(record)
        except Exception:   # noqa: BLE001
            AUDIT_LOGGER.exception("A parity audit sink failed.")
    return record


@contextmanager
def audit_captured() -> Iterator[list[dict[str, Any]]]:
    """For tests: collect the records written inside the block, and leave the other sinks alone."""
    captured: list[dict[str, Any]] = []
    sink: AuditSink = captured.append
    AUDIT_SINKS.append(sink)
    try:
        yield captured
    finally:
        AUDIT_SINKS.remove(sink)
