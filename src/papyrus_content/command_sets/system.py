"""The registered commands of ``papyrus system``: what the site's infrastructure is doing, read by the site's admin group (PPY-7f1d9e).

Four read commands. The operator commands of the group (rebuilds, projection, backfills, copies) have no registered command: they are CLI-only verbs that wrap
an existing function (``Verb.cli_function``) and need ``--auth iam``.
"""
from __future__ import annotations

from ..command_registry import STAFF, STRING, RegisteredCommand


def _command(command: str, handler: str, optional: dict | None = None) -> RegisteredCommand:
    return RegisteredCommand("system", command, STAFF, handler, {}, optional or {})


COMMANDS: tuple[RegisteredCommand, ...] = (
    _command("deployments-show", "system_deployments_status", {"limit": {"type": "integer", "minimum": 1, "maximum": 20}}),
    _command("costs-show", "system_costs_summary", {"period": {"type": "string", "enum": ["day", "week", "month"]}, "responsibility": STRING}),
    _command("costs-impact", "system_costs_impact"),
    _command("corpora-show", "system_corpora_status", {"corpusKey": STRING}),
    _command("config-show", "system_config_show"),
)
