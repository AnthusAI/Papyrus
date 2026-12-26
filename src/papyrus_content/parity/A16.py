"""Work item A16: the site settings an admin changes (publish approval and the two story-history settings) moved onto the caller's own site sign-in.

Three verbs move, all admin writes:

* ``system config start-spime-history`` and ``system config set-spime-mode`` run their existing functions unchanged through the adapter. The site lets the admin group write
  the one settings row they change.
* ``system config set-publish-approval`` gets its own handler here because the old function records the writer as the command line and answers nothing about the previous value.
  The handler names the person (and the agent behind the call), refuses an agent that turns approval off, and leaves a second audit record holding the value before and after.

Four verbs stay in the ledger, each with its reason written there: ``system content prune-attachments`` lists and deletes bucket objects with the aws command line, and
``system site create-publication``, ``system content recount-newsroom-summary`` and ``system messages repair-status`` write rows (the corpus, the summary payload, the Message
status) that the site's data API lets no signed-in group write, so on a caller's token the site would refuse them.
"""
from __future__ import annotations

import json
from dataclasses import replace

from ..grammar import system
from ..publish_gate import APPROVAL_VALUES, NOT_REQUIRED, read_settings, set_publish_approval
from .adapter import module_parts, move_wrapped_verb
from .audit import AUDIT_SINKS, AUDIT_LOGGER, audit_record
from .roles import ADMIN, ParityDeclaration, role_of_caller

ADMIN_WRITE = ParityDeclaration(least_role=ADMIN)
ADMIN_WRITE_WITH_A_DRY_RUN = ParityDeclaration(least_role=ADMIN, no_instruction_flags=("dryRun",))
PUBLISH_APPROVAL_WORDS = "system config set-publish-approval"


def _person_and_agent_names(principal) -> str:
    person = getattr(principal, "delegated_by", None) or getattr(principal, "subject", "")
    if getattr(principal, "is_agent", False):
        return f"{person} (through the agent {principal.subject})"
    return person


def _record_before_and_after(principal, staff, arguments: dict, before: str, after: str, written: bool) -> None:
    record = audit_record(principal, words=PUBLISH_APPROVAL_WORDS, role=role_of_caller(principal, staff), writes=True, arguments=arguments,
                          outcome="changed" if written else "dry-run")
    record.update({"approvalBefore": before, "approvalAfter": after, "changed": before != after})
    for sink in list(AUDIT_SINKS):
        try:
            sink(record)
        except Exception:   # noqa: BLE001 - a failing sink never turns a finished write into a failure
            AUDIT_LOGGER.exception("A parity audit sink failed.")


def _set_publish_approval_on_the_callers_token(staff, principal, **arguments) -> dict:
    from ..command_runner import InvalidArgument, ToolForbidden

    approval = arguments.get("approval")
    if approval not in APPROVAL_VALUES:
        raise InvalidArgument(f"--approval must be one of {', '.join(APPROVAL_VALUES)}.", field="approval")
    if approval == NOT_REQUIRED and getattr(principal, "is_agent", False):
        raise ToolForbidden("papyrus system config set-publish-approval cannot turn publish approval off for an agent: only a person decides that publishing needs no approval. "
                            "Ask the person to run it.")
    written = not arguments.get("dryRun")
    before = read_settings(staff.client)["approval"]
    if written:
        set_publish_approval(staff.client, approval, by=_person_and_agent_names(principal))
    _record_before_and_after(principal, staff, arguments, before, approval, written)
    payload = {"ok": True, "dryRun": not written, "before": before, "approval": approval, "changed": before != approval}
    text = json.dumps(payload, indent=2) if arguments.get("json") else f"publish-gate\tapproval {before} -> {approval}\t{'written' if written else 'dry run (nothing written)'}"
    answer = {"text": text + "\n", "exitCode": 0}
    if arguments.get("json"):
        answer["json"] = payload
    return answer


WRAPPED_VERBS = {verb.path: verb for verb in system.VERBS}


def _moved(words: str, declaration: ParityDeclaration, *, examples: tuple[str, ...] = (), own_handler=None):
    move = move_wrapped_verb(WRAPPED_VERBS[tuple(words.split())], declaration)
    move = replace(move, command=replace(move.command, writes="writes"))
    if examples:
        move = replace(move, verb=replace(move.verb, examples=examples))
    if own_handler:
        move = replace(move, handler=own_handler)
    return move


MOVES = (
    _moved("system config start-spime-history", ADMIN_WRITE, examples=("papyrus system config start-spime-history",)),
    _moved("system config set-spime-mode", ADMIN_WRITE, examples=("papyrus system config set-spime-mode published",)),
    _moved(PUBLISH_APPROVAL_WORDS, ADMIN_WRITE_WITH_A_DRY_RUN, examples=("papyrus system config set-publish-approval --approval required --dry-run",), own_handler=_set_publish_approval_on_the_callers_token),
)

MOVED, COMMANDS, VERBS, HANDLERS = module_parts(MOVES)
