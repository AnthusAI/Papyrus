"""The registered commands of ``papyrus system``: what the site's infrastructure is doing, read by the site's admin group (PPY-7f1d9e).

Four read commands. The operator commands of the group (rebuilds, projection, backfills, copies) have no registered command: they are CLI-only verbs that wrap
an existing function (``Verb.cli_function``) and need ``--auth iam``. None is a named MCP tool.
"""
from __future__ import annotations

from ..command_registry import STAFF, STRING, RegisteredCommand


def _command(command: str, handler: str, description: str, optional: dict | None = None) -> RegisteredCommand:
    return RegisteredCommand("system", command, STAFF, handler, description, {}, optional or {}, named_tool=False)


COMMANDS: tuple[RegisteredCommand, ...] = (
    _command("deployments-status", "system_deployments_status", "The recent build and deploy jobs of the site's CMS, reader and staging builds: status, kind, commit, start and end.",
             {"limit": {"type": "integer", "minimum": 1, "maximum": 20}}),
    _command("costs-summary", "system_costs_summary", "What the site's AI spend is in the current day, week and month, whether runs are halted and why.",
             {"period": {"type": "string", "enum": ["day", "week", "month"]}, "responsibility": STRING}),
    _command("corpora-status", "system_corpora_status", "The site's corpora: item counts, whether the catalog file exists in storage and whether it matches the records.", {"corpusKey": STRING}),
    _command("config-show", "system_config_show", "The site's deployed configuration, its editorial settings and its publish approval setting."),
)
