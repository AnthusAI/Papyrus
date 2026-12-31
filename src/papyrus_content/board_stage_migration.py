"""One-time migration of the Story board's stages (epic PPY-7165d2, Ryan 2026-12-13 and 2026-12-14).

The board is now idea, reporting, review, published, held and spiked. Assignment, copywriting, illustration and typesetting are gone as stages (a hard break:
nothing reads them as another stage), so each Story still carrying one is moved by this command, once per site:

* Every Story at assignment, copywriting, illustration or typesetting goes to ``reporting``, where development is a checklist (research, outline, draft, copy edit,
  illustration, typesetting).
* A Story whose development steps are all closed (done, skipped with a reason or not applicable) goes to ``review`` instead: it is ready for the checks and a
  person's review. This is the same test the move into review applies (``story_checklist.require_development_complete``).

It is a dry run unless ``--apply`` is given, the one command in the grammar that is: it is a bulk rewrite of live stages that a person runs deliberately after the
release that carries it. It also lists, and never rewrites, the other records that name a removed stage (a story-state Automation, a site's own procedure step):
which new stage each should use is a person's decision. It delivers no story-state triggers; moves are recorded on each version (``stageMoves``) as the migration.
"""
from __future__ import annotations

import json
import sys
from typing import Any

from .content_item_lifecycle import DEVELOPMENT_STAGE, REMOVED_BOARD_STAGES, REVIEW_STAGE, is_story_item_type
from .options import parse_options

ACTOR = "board-stage-migration"
REASON = "Board stages changed to idea, reporting, review, published (PPY-7165d2)"


def _stage_heads(client, stage: str) -> list[dict[str, Any]]:
    """The current row of every Story at ``stage``, through the stage index (one partition per stage, then the rows by id): no table is scanned.
    The head stage index is not used to find them: a head row whose key is missing or lacks the site's tenant is not in it, and the head index
    backfill never reads a removed stage, so such a Story could be reached by neither command."""
    from .tenancy import rows_for_tenant

    rows_at_the_stage = rows_for_tenant("Item", getattr(client, "tenant_id", None), client.list_by_index("itemHeadFieldsWithKeyByStage", stage))
    heads = [row for row in rows_at_the_stage if row.get("versionState") != "superseded"]
    found = client.get_records_by_id("Item", [row["id"] for row in heads if row.get("id")])
    return sorted((row for row in found.values() if is_story_item_type(row.get("type"))), key=lambda row: row["id"])


def development_is_complete(client, lineage: str) -> bool:
    """True when every required development step of the Story is closed. A stored step answers for itself, except that an open one the records now prove done counts as
    closed (the checklist catches up on the next change); a step with no stored item is judged by the records alone."""
    from .newsroom_process import CLOSED_STATES, DONE, Procedure, assess, procedure_of, story_facts
    from .story_checklist import OPEN, read_steps, template_steps

    facts = story_facts(client, lineage)
    procedure: Procedure = procedure_of(client)
    evidence = {row["key"]: row["state"] for row in assess(facts, procedure)["steps"]}
    stored = {row["stepKey"]: row for row in read_steps(client, lineage)}
    for step in template_steps(procedure):
        if step.stage != DEVELOPMENT_STAGE or step.optional:
            continue
        row = stored.get(step.key)
        if row is None:
            if evidence.get(step.key) not in CLOSED_STATES:
                return False
        elif row.get("state") == OPEN and evidence.get(step.key) != DONE:
            return False
    return True


def plan_story_moves(client) -> list[dict[str, Any]]:
    """``[{"lineage", "id", "from", "to"}]``: where each Story on a removed stage goes."""
    moves = []
    for stage in REMOVED_BOARD_STAGES:
        for row in _stage_heads(client, stage):
            lineage = row.get("lineageId") or row["id"]
            ready = False
            try:
                ready = development_is_complete(client, lineage)
            except Exception as error:  # noqa: BLE001 - a Story whose records cannot be read goes to reporting, where its checklist says what is left
                print(f"board-stages\tunreadable\t{lineage}\t{type(error).__name__}: {str(error)[:120]}", file=sys.stderr)
            moves.append({"lineage": lineage, "id": row["id"], "from": stage, "to": REVIEW_STAGE if ready else DEVELOPMENT_STAGE})
    return moves


def stale_stage_records(client) -> dict[str, list[str]]:
    """The records other than Stories that name a removed stage, for a person to rewrite: story-state Automations (``onStage`` or ``nextStage``) and the steps of the
    site's own procedure document. A site that keeps none returns empty lists."""
    from .automations import read_record
    from .story_triggers import is_stage_trigger

    automations = []
    for row in client.list_records("Automation"):
        record = read_record(row)
        if is_stage_trigger(record["trigger"]):
            config = record["trigger"].get("config") or {}
            if config.get("onStage") in REMOVED_BOARD_STAGES or config.get("nextStage") in REMOVED_BOARD_STAGES:
                automations.append(f"{record['id']} (on {config.get('onStage')}, next {config.get('nextStage')})")
    steps = []
    from .guidelines import GuidelineStore

    found = GuidelineStore(client).read("procedure")
    for entry in ((found or {}).get("document") or {}).get("steps") or []:
        if isinstance(entry, dict) and entry.get("stage") in REMOVED_BOARD_STAGES:
            steps.append(f"{entry.get('key')} (stage {entry.get('stage')})")
    return {"automations": automations, "procedureSteps": steps}


def apply_moves(client, moves: list[dict[str, Any]]) -> dict[str, int]:
    """Moves each Story. A move to review brings the Story's checklist up to date first, so the gate reads the same records the plan did; a Story the gate still refuses
    goes to reporting instead."""
    from .story_checklist import ChecklistError, sync_checklist
    from .story_reporting import move_story_stage

    done = {"moved": 0, "heldAtReporting": 0, "failed": 0}
    for move in moves:
        target = move["to"]
        try:
            if target == REVIEW_STAGE:
                sync_checklist(client, move["lineage"], wakes_nobody=True)
            try:
                move_story_stage(client, move["lineage"], target, actor=ACTOR, reason=REASON, wakes_nobody=True)
            except ChecklistError:
                target = DEVELOPMENT_STAGE
                done["heldAtReporting"] += 1
                move_story_stage(client, move["lineage"], target, actor=ACTOR, reason=REASON, wakes_nobody=True)
            done["moved"] += 1
        except Exception as error:  # noqa: BLE001 - one Story that cannot move is reported, and the rest still move
            done["failed"] += 1
            print(f"board-stages\tfailed\t{move['lineage']}\t{type(error).__name__}: {str(error)[:160]}", file=sys.stderr)
    return done


def report_of(moves: list[dict[str, Any]], stale: dict[str, list[str]]) -> dict[str, Any]:
    counts: dict[str, dict[str, int]] = {}
    for move in moves:
        counts.setdefault(move["from"], {}).setdefault(move["to"], 0)
        counts[move["from"]][move["to"]] += 1
    return {"stories": len(moves), "toReporting": sum(1 for move in moves if move["to"] == DEVELOPMENT_STAGE),
            "toReview": sum(1 for move in moves if move["to"] == REVIEW_STAGE), "byStage": counts, **stale}


def migrate_board_stages(flags: list[str]) -> None:
    """``papyrus system content migrate-board-stages [--apply] [--json]``: a dry run unless ``--apply`` is given."""
    from .graphql_authoring import create_authoring_client
    from .operator_errors import require_operator_lane

    options = parse_options(flags)
    apply = bool(options.get("apply"))
    require_operator_lane("system content migrate-board-stages", "the Stories' stages", writing=apply)
    from .request_meter import sweep

    client, _ = create_authoring_client()
    with sweep("board-stage-migration"):   # a one-time pass over every Story on a removed stage: it is not a request-budgeted command
        moves = plan_story_moves(client)
        report = report_of(moves, stale_stage_records(client))
    if options.get("json"):
        print(json.dumps(report, sort_keys=True))
    else:
        print(f"board-stages\t{'applying' if apply else 'dry run'}\t{report['stories']} stories\t{report['toReporting']} to reporting\t{report['toReview']} to review")
        for stage, targets in sorted(report["byStage"].items()):
            print(f"board-stages\tfrom\t{stage}\t" + "\t".join(f"{count} to {target}" for target, count in sorted(targets.items())))
        for label, key in (("automation", "automations"), ("procedure-step", "procedureSteps")):
            for entry in report[key]:
                print(f"board-stages\tneeds-a-person\t{label}\t{entry}")
    if apply:
        with sweep("board-stage-migration"):
            outcome = apply_moves(client, moves)
        print(f"board-stages\tapplied\t{outcome['moved']} moved\t{outcome['heldAtReporting']} held at reporting\t{outcome['failed']} failed")
        if outcome["failed"]:
            raise SystemExit(1)
    else:
        print("board-stages\tdry run\tnothing written; rerun with --apply to move these Stories")
