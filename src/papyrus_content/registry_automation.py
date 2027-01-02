"""The registered commands of the automation and distribution groups (PPY-50ce3b): assignments, procedures, monitors, announcements and reviews.

Every command here is reached by its words, on the papyrus and papyrus_write tools and the CLI. A command that runs a row of the operation table names it in
``operation`` and is run by ``StaffAutomationCommands.run_operation``; its flags are derived from the row, so nothing about an operation is written twice.
"""
from __future__ import annotations

from .agent_rungs import RUNGS
from .command_registry import RegisteredCommand, STAFF, STRING
from .images.operations import BY_NAME

_SCALAR = ("string", "integer", "boolean")
RUN_LIMIT = {"type": "integer", "minimum": 1, "maximum": 10}   # automations.DEFAULT_RUN_LIMIT: the runs the site returns for one automation
ENTRY = {"entry": {"type": "string", "minLength": 1}}   # one list's settings as a YAML or JSON document
EMAIL_SETTINGS = {"emailSettings": {"type": "string", "minLength": 1}}   # the site's email look as a YAML or JSON document, for the preview of an issue
OUTPUT_FILES = {"html": STRING, "plainText": STRING}   # files the command line writes the message to; the hosted tools get the message in the answer
CHANGES = {"changes": {"type": "string", "minLength": 1}}      # a YAML or JSON document of the settings that are lists and records, not flags


def _rule(property_: dict) -> dict:
    return {key: property_[key] for key in ("type", "enum", "minLength", "minimum", "maximum") if key in property_}


def operation_command(group: str, command: str, name: str, *, only: tuple[str, ...] | None = None, required: tuple[str, ...] | None = None,
                      extra: dict | None = None, operator_extra: dict | None = None) -> RegisteredCommand:
    """The command that runs operation ``name``: its scalar inputs become the arguments (``only`` narrows them, ``required`` replaces the table's own list)."""
    item = BY_NAME[name]
    properties = item.input.get("properties", {})
    keep = [key for key in properties if (only is None or key in only) and isinstance(properties[key].get("type"), str) and properties[key]["type"] in _SCALAR]
    needed = [key for key in keep if key in item.input.get("required", ())] if required is None else list(required)
    return RegisteredCommand(group, command, STAFF, "run_operation", {key: _rule(properties[key]) for key in needed},
                             {**{key: _rule(properties[key]) for key in keep if key not in needed}, **(extra or {})},
                             writes="reads" if item.effect == "read" else "writes", operation=name, operator_extra=operator_extra or {})


def _cmd(group: str, command: str, handler: str, required: dict | None = None, optional: dict | None = None, writes: str = "reads") -> RegisteredCommand:
    return RegisteredCommand(group, command, STAFF, handler, required or {}, optional or {}, writes=writes)


def _announcements() -> tuple[RegisteredCommand, ...]:
    op = lambda command, name, **options: operation_command("announcements", command, name, **options)   # noqa: E731
    return (
        op("scheduled-list", "announcements_scheduled"), op("history-list", "announcements_recent"), op("preview", "announcements_dry_run"),
        op("deliveries-preview", "announcements_preview", extra=EMAIL_SETTINGS, operator_extra=OUTPUT_FILES), op("stories-list", "announcements_where"), op("blocked-list", "announcements_blocked"),
        op("explain", "announcements_explain"), op("missed-list", "announcements_missed"), op("hashtags-list", "announcements_hashtags"), op("opportunities-search", "announcements_opportunities_search"), op("versions-list", "announcements_versions"),
        op("save-revision", "announcements_draft"), op("candidates-select", "announcements_candidate_choose"), op("pins-update", "announcements_pinned_change"),
        op("unlock", "announcements_unlock"), op("examples-create", "announcements_example"), op("set-preferred-version", "announcements_preferred"),
        op("threads-show", "announcements_thread_show"), op("threads-create", "announcements_thread_start", extra=CHANGES), op("threads-save-revision", "announcements_thread_save", extra=CHANGES), op("schedule", "announcements_schedule"),
        op("release", "announcements_release"), op("retry", "announcements_retry"), op("recheck", "announcements_recheck"), op("withdraw", "announcements_withdraw"), op("correct", "announcements_correct"),
        op("posts-create", "announcements_record_manual"), op("pause", "announcements_pause"), op("resume", "announcements_resume"),
        op("budget-show", "announcements_account_status"), op("set-budget", "announcements_settings_set", only=("budget", "billingCycleDay"), required=("budget",)),
        op("settings-show", "announcements_settings_show"), op("settings-update", "announcements_settings_set", extra=CHANGES),
        op("settings-check", "announcements_settings_check", extra=CHANGES), op("review-show", "announcements_review_show"), op("set-review", "announcements_review_set"),
        op("set-delivery-review", "announcements_delivery_review_set"), op("lists-show", "announcements_lists_show"), op("lists-check", "announcements_lists_check", extra=ENTRY), op("lists-assemble", "announcements_lists_assemble"),
        # The roundup issues: read from the announcement records, so every site has them; the test send is the site's own mailer, asked as the person signed in (PPY-e490d0).
        _cmd("announcements", "issues-list", "newsletter_issues_list", {}, {"listId": STRING, "status": STRING, "limit": {"type": "integer", "minimum": 1, "maximum": 200}}),
        _cmd("announcements", "issues-show", "newsletter_issue_show", {"delivery": STRING}),
        _cmd("announcements", "deliveries-test-send", "newsletter_test_send", {"delivery": STRING}, {"dryRun": {"type": "boolean"}, "to": STRING}, writes="writes"),
        _cmd("announcements", "deliveries-render", "newsletter_email_show", {"delivery": STRING}),
        _cmd("announcements", "copies-show", "newsletter_test_status", {"message": STRING}),
        _cmd("announcements", "testers-list", "newsletter_testers_list"),
        _cmd("announcements", "testers-create", "newsletter_testers_add", {"address": STRING}, writes="writes"),
        _cmd("announcements", "testers-delete", "newsletter_testers_remove", {"address": STRING}, writes="writes"),
        op("lists-update", "announcements_lists_update", extra=ENTRY), op("lists-delete", "announcements_lists_delete"), op("connection-show", "announcements_account_connect"),
        op("learned-show", "announcements_learned_rules_show"), op("learned-propose", "announcements_learned_rules_propose"), op("learned-learn", "announcements_learned_rules_learn"), op("learned-list", "announcements_learned_list"), op("examples-stop", "announcements_example_stop"),
        op("learned-accept", "announcements_learned_rules_accept"), op("learned-reject", "announcements_learned_rules_reject"), op("learned-retire", "announcements_learned_rules_retire"),
        op("linkedin-show", "announcements_linkedin_status"), op("linkedin-author", "announcements_linkedin_set_author"), op("linkedin-mode", "announcements_linkedin_set_mode"), op("linkedin-connect", "announcements_linkedin_connect"),
        op("linkedin-complete", "announcements_linkedin_complete"), op("linkedin-disconnect", "announcements_linkedin_disconnect"),
    )


def _procedures() -> tuple[RegisteredCommand, ...]:
    op = lambda command, name, **options: operation_command("procedures", command, name, **options)   # noqa: E731
    return (
        _cmd("procedures", "list", "procedures_list"),
        _cmd("procedures", "show", "procedure_get", {"id": STRING}),
        _cmd("procedures", "runs-list", "procedure_runs", {"id": STRING}, {"limit": RUN_LIMIT}),
        _cmd("procedures", "runs-show", "procedure_run_get", {"run": STRING}),
        op("pauses-list", "agents_pauses"),
        # dryRun is the operator's: --dry-run on the command line with --auth iam, never an argument of the hosted tools.
        RegisteredCommand("procedures", "run", STAFF, "procedure_start", {"id": STRING}, {"input": {"type": "object"}}, writes="writes",
                          operator_extra={"dryRun": {"type": "boolean"}}),
        op("wake", "agents_wake"), op("redirect", "agents_redirect"), op("overdue-wake", "agents_wake_overdue"), op("pause", "agents_pause"), op("resume", "agents_resume"),
        # The automation ladder (PPY-05512f): the same check, preview and write as the console's rung board. The definition folders are the command line's own local inputs.
        RegisteredCommand("procedures", "adopt", STAFF, "procedure_adopt", {"id": STRING, "responsibility": STRING},
                          {"movingFrom": STRING, "onInstructionOf": STRING, "quote": STRING, "agent": STRING, "dryRun": {"type": "boolean"}}, writes="writes"),
        RegisteredCommand("procedures", "set-rung", STAFF, "procedure_set_rung", {"id": STRING, "rung": {"type": "string", "enum": list(RUNGS)}, "reason": STRING},
                          {"scope": {**STRING, "repeatable": True}, "apply": {"type": "boolean"}}, writes="writes", operator_extra={"dir": STRING, "core": STRING}),
        op("runs-undo", "agents_undo"), op("runbook-show", "agents_runbook"), op("evidence-show", "agents_evidence"),
    )


AUTOMATION_COMMANDS: tuple[RegisteredCommand, ...] = (
    _cmd("assignments", "create", "assignment_create", {"story": STRING, "kind": {"type": "string", "enum": ["research", "reporting", "handoff"]}},
         {"title": STRING, "direction": STRING, "section": STRING, "type": STRING, "priority": {"type": "integer", "minimum": 0, "maximum": 100}, "responsibility": STRING},
         writes="writes"),
    _cmd("assignments", "apply-research-packet", "assignment_apply_research_packet", {"assignment": STRING, "research": STRING}, {"researchMode": STRING, "dryRun": {"type": "boolean"}}, writes="writes"),
    *_procedures(),
    _cmd("monitors", "list", "monitors_list", {},
         {"section": {"type": "string", "enum": ["feeds", "runs", "router-runs", "items", "email-submissions", "classifier-status", "feedback-waiting"]}, "cursor": STRING,
          "held": {"type": "boolean"}, "scope": {"type": "string", "enum": ["publication", "all"]}}),
    _cmd("monitors", "show", "monitor_get", {"id": STRING}),
    # The data API of monitors (PPY-596f35): the definition of any monitor type as data. A site changes its own; a shared monitor's source is an admin's (--scope all).
    _cmd("monitors", "status", "monitor_status", {"id": STRING}, {"scope": {"type": "string", "enum": ["publication", "all"]}}),
    _cmd("monitors", "create", "monitor_create", {"id": STRING, "type": STRING}, {"settings": {"type": "object"}, "routing": {"type": "object"}, "reason": STRING,
                                                                               "scope": {"type": "string", "enum": ["publication", "all"]}}, writes="writes"),
    _cmd("monitors", "update", "monitor_update", {"id": STRING}, {"settings": {"type": "object"}, "routing": {"type": "object"}, "reason": STRING,
                                                                "scope": {"type": "string", "enum": ["publication", "all"]}}, writes="writes"),
    _cmd("monitors", "run", "monitor_run", {"id": STRING}, {"mode": {"type": "array", "items": {"type": "string", "enum": ["sections", "searches", "trends"]}}, "reason": STRING,
                                                          "scope": {"type": "string", "enum": ["publication", "all"]}}, writes="writes"),
    _cmd("monitors", "enable", "monitor_enable", {"id": STRING}, {"reason": STRING, "scope": {"type": "string", "enum": ["publication", "all"]}}, writes="writes"),
    _cmd("monitors", "disable", "monitor_disable", {"id": STRING}, {"reason": STRING, "scope": {"type": "string", "enum": ["publication", "all"]}}, writes="writes"),
    _cmd("monitors", "pause", "monitor_pause_site", {"publication": STRING}, {"monitor": STRING, "dryRun": {"type": "boolean"}, "reason": STRING,
                                                                                  "scope": {"type": "string", "enum": ["publication", "all"]}}, writes="writes"),
    _cmd("monitors", "prime-rubric", "monitor_prime_rubric", {"id": STRING}, {"send": {"type": "boolean"}, "reason": STRING, "body": STRING, "replaces": STRING}, writes="writes"),
    _cmd("monitors", "resume", "monitor_resume_site", {"publication": STRING}, {"monitor": STRING, "dryRun": {"type": "boolean"}, "reason": STRING,
                                                                                    "scope": {"type": "string", "enum": ["publication", "all"]}}, writes="writes"),
    *_announcements(),
)
