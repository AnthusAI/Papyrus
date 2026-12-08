"""The registered commands of the automation and distribution groups (PPY-50ce3b): assignments, procedures, monitors, announcements and reviews.

Every command here is reached only through the papyrus grammar (``named_tool=False``). A command that runs a row of the operation table names it in
``operation`` and is run by ``StaffAutomationCommands.run_operation``; its flags are derived from the row, so nothing about an operation is written twice.
"""
from __future__ import annotations

from .command_registry import RegisteredCommand, STAFF, STRING
from .images.operations import BY_NAME

_SCALAR = ("string", "integer", "boolean")
RUN_LIMIT = {"type": "integer", "minimum": 1, "maximum": 10}   # automations.DEFAULT_RUN_LIMIT: the runs the site returns for one automation
CHANGES = {"changes": {"type": "string", "minLength": 1}}      # a YAML or JSON document of the settings that are lists and records, not flags


def _rule(property_: dict) -> dict:
    return {key: property_[key] for key in ("type", "enum", "minLength", "minimum", "maximum") if key in property_}


def operation_command(group: str, command: str, name: str, *, only: tuple[str, ...] | None = None, required: tuple[str, ...] | None = None,
                      extra: dict | None = None) -> RegisteredCommand:
    """The command that runs operation ``name``: its scalar inputs become the arguments (``only`` narrows them, ``required`` replaces the table's own list)."""
    item = BY_NAME[name]
    properties = item.input.get("properties", {})
    keep = [key for key in properties if (only is None or key in only) and isinstance(properties[key].get("type"), str) and properties[key]["type"] in _SCALAR]
    needed = [key for key in keep if key in item.input.get("required", ())] if required is None else list(required)
    return RegisteredCommand(group, command, STAFF, "run_operation", item.summary, {key: _rule(properties[key]) for key in needed},
                             {**{key: _rule(properties[key]) for key in keep if key not in needed}, **(extra or {})},
                             writes="reads" if item.effect == "read" else "writes", operation=name, named_tool=False)


def _cmd(group: str, command: str, handler: str, description: str, required: dict | None = None, optional: dict | None = None, writes: str = "reads") -> RegisteredCommand:
    return RegisteredCommand(group, command, STAFF, handler, description, required or {}, optional or {}, writes=writes, named_tool=False)


def _announcements() -> tuple[RegisteredCommand, ...]:
    op = lambda command, name, **options: operation_command("announcements", command, name, **options)   # noqa: E731
    return (
        op("list-scheduled", "announcements_scheduled"), op("history", "announcements_recent"), op("preview", "announcements_dry_run"),
        op("preview-delivery", "announcements_preview"), op("list-for-story", "announcements_where"), op("list-blocked", "announcements_blocked"),
        op("explain", "announcements_explain"), op("list-hashtags", "announcements_hashtags"), op("list-versions", "announcements_versions"),
        op("save-draft", "announcements_draft"), op("choose-candidate", "announcements_candidate_choose"), op("change-pinned-block", "announcements_pinned_change"),
        op("unlock", "announcements_unlock"), op("record-example", "announcements_example"), op("save-preferred-version", "announcements_preferred"),
        op("release", "announcements_release"), op("retry", "announcements_retry"), op("withdraw", "announcements_withdraw"), op("correct", "announcements_correct"),
        op("record-manual-post", "announcements_record_manual"), op("pause", "announcements_pause"), op("resume", "announcements_resume"),
        op("show-budget", "announcements_account_status"), op("set-budget", "announcements_settings_set", only=("budget", "billingCycleDay"), required=("budget",)),
        op("show-settings", "announcements_settings_show"), op("update-settings", "announcements_settings_set", extra=CHANGES),
        op("check-settings", "announcements_settings_check", extra=CHANGES), op("show-review", "announcements_review_show"), op("set-review", "announcements_review_set"),
        op("set-delivery-review", "announcements_delivery_review_set"), op("show-connect-link", "announcements_account_connect"),
    )


def _procedures() -> tuple[RegisteredCommand, ...]:
    op = lambda command, name, **options: operation_command("procedures", command, name, **options)   # noqa: E731
    return (
        _cmd("procedures", "list", "procedures_list", "List the site's procedures (automations) with their last run."),
        _cmd("procedures", "show", "procedure_get", "Read one procedure (automation): its trigger, input, limits and last run.", {"id": STRING}),
        _cmd("procedures", "list-runs", "procedure_runs", "List a procedure's recent runs, newest first, with what each cost.", {"id": STRING}, {"limit": RUN_LIMIT}),
        _cmd("procedures", "show-run", "procedure_run_get", "Read one run, with what it wrote when that can be read.", {"run": STRING}),
        op("list-pauses", "agents_pauses"),
        # dryRun is the operator's: --dry-run on the command line with --auth iam, never an argument of the hosted tools.
        RegisteredCommand("procedures", "run", STAFF, "procedure_start", "Start a run of a procedure now.", {"id": STRING}, {"input": {"type": "object"}}, writes="writes",
                          operator_extra={"dryRun": {"type": "boolean"}}, named_tool=False),
        op("wake", "agents_wake"), op("redirect", "agents_redirect"), op("wake-overdue", "agents_wake_overdue"), op("pause", "agents_pause"), op("resume", "agents_resume"),
        op("undo-run", "agents_undo"),
    )


AUTOMATION_COMMANDS: tuple[RegisteredCommand, ...] = (
    _cmd("assignments", "create", "assignment_create", "Create an assignment on a Story: research, reporting, or a handoff to an agent.",
         {"story": STRING, "kind": {"type": "string", "enum": ["research", "reporting", "handoff"]}},
         {"title": STRING, "direction": STRING, "section": STRING, "type": STRING, "priority": {"type": "integer", "minimum": 0, "maximum": 100}, "responsibility": STRING},
         writes="writes"),
    *_procedures(),
    _cmd("monitors", "list", "monitors_list", "List the site's monitoring: feeds, or one page of runs, router runs, items, email submissions or classifier status.", {},
         {"section": {"type": "string", "enum": ["feeds", "runs", "router-runs", "items", "email-submissions", "classifier-status"]}, "cursor": STRING,
          "held": {"type": "boolean"}, "scope": {"type": "string", "enum": ["publication", "all"]}}),
    _cmd("monitors", "show", "monitor_get", "Read one monitoring feed.", {"id": STRING}),
    *_announcements(),
)
