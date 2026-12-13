"""``papyrus stories quality teach`` and ``papyrus stories quality prove``: the two setup steps of a site's quality cyclotron (PPY-d1e586).

They are the Section cyclotron's ``references teach-site-sections`` and ``references prove-site-sections`` for the star suggestion, one Story type at a time:

* ``teach`` teaches each type's cyclotron from the star ratings people gave (and the comments they left) and saves its store to the site's own bucket, where the rating
  agent reads it. Run it when a site is set up and again after people have rated more Stories, because the agent only decides: it never reads the ratings.
* ``prove`` measures, for each type, how often the decision (behind the site's quality rubric, mission and policy) agrees with held-out person ratings, and saves the
  report to the site's bucket beside the store. Dry run by default: it lists what is provable and makes no model call. The agent suggests for a type only with a proof for
  the guidance as it is now (``story_quality_proof.quality_gate``), so run it again after the rubric changes.

Both need AWS credentials (``papyrus --auth iam``) and the decision model's key in the environment, as the Section commands do.
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import tempfile
from typing import Any, Mapping

from .story_quality_cyclotron import quality_plan, rated_by_type, proof_uri, decision_model, guidance_context


def _services(options: Mapping[str, Any]):
    from .graphql_authoring import create_authoring_client
    from .reference_section import sections_of
    from .relevance_sweep import S3SnapshotStore
    from .section_on_accept import cli_site

    tenant, bucket = cli_site(options)
    client, _ = create_authoring_client()
    sections = [{**row, "enabled": row.get("enabled") is not False and row.get("enabledStatus") != "disabled"} for row in sections_of(client)]
    return tenant, bucket, client, sections, S3SnapshotStore()


def _wanted(options: Mapping[str, Any], found: Mapping[str, Any]) -> dict[str, Any]:
    story_type = options.get("type")
    if story_type in (None, True):
        return dict(found)
    return {story_type: found[story_type]} if story_type in found else {}


def stories_quality_teach(flags: list[str]) -> None:
    """papyrus stories quality teach [--type T] [--tenant ID] [--bucket NAME] [--json]"""
    from .options import parse_options
    from .relevance_cyclotron import decision_model_from_environment, optimizer_from_environment
    from .section_on_accept import now_text
    from .story_quality_teach import opened_quality_store, teach

    options = parse_options(flags)
    tenant, bucket, client, sections, snapshots = _services(options)
    results = {}
    for story_type, rated in _wanted(options, rated_by_type(client)).items():
        scratch = tempfile.mkdtemp(prefix="story-quality-")
        try:
            plan = quality_plan(tenant_id=tenant, bucket=bucket, story_type=story_type, local_path=os.path.join(scratch, "store"), optimizer=True)
            guidance = guidance_context(client, story_type)
            with opened_quality_store(plan, client=client, snapshots=snapshots, model=decision_model(decision_model_from_environment(plan), client, story_type),
                                      optimizer=optimizer_from_environment(plan), worker=f"{socket.gethostname()}:{os.getpid()}", now=now_text, scratch=False) as cyclotron:
                results[story_type] = {"ratedStories": len(rated), **teach(cyclotron, plan, rated, sections=sections, guidance_text=guidance["text"]), "store": plan.s3_prefix}
        finally:
            shutil.rmtree(scratch, ignore_errors=True)
    if options.get("json"):
        print(json.dumps(results, indent=2, sort_keys=True))
        return
    if not results:
        print("stories\tquality\tteach\tnothing\tno Story of that type has been rated three to five stars by a person")
    for story_type, result in results.items():
        print(f"stories\tquality\tteach\t{story_type}\trated\t{result['ratedStories']}\treviewed\t{result['reviewed']}\tprimed\t{result['primed']}\tretracted\t{result['retracted']}\tstore\t{result['store']}")
        for warning in result["warnings"]:
            print(f"stories\tquality\tteach\t{story_type}\twarning\t{warning}")


def stories_quality_prove(flags: list[str]) -> None:
    """papyrus stories quality prove --proof-id ID [--type T] [--folds N] [--apply] [--tenant ID] [--bucket NAME] [--json]"""
    from .options import parse_options
    from .priming_proof import DEFAULT_FOLD_COUNT
    from .relevance_cyclotron import decision_model_from_environment, decision_model_identity
    from .story_quality_decision import store_proof
    from .story_quality_proof import prove_story_type

    options = parse_options(flags)
    proof_id = options.get("proof-id")
    if not isinstance(proof_id, str) or not proof_id.strip():
        raise ValueError("stories quality prove requires --proof-id <id>.")
    apply = bool(options.get("apply"))
    folds = int(options["folds"]) if isinstance(options.get("folds"), str) else DEFAULT_FOLD_COUNT
    tenant, bucket, client, sections, snapshots = _services(options)
    reports = {}
    for story_type, rated in _wanted(options, rated_by_type(client)).items():
        scratch = tempfile.mkdtemp(prefix="story-quality-")
        try:
            plan = quality_plan(tenant_id=tenant, bucket=bucket, story_type=story_type, local_path=os.path.join(scratch, "store"), optimizer=False)
            report = prove_story_type(story_type, rated, plan=plan, client=client, sections=sections, model=decision_model_from_environment(plan) if apply else None,
                                      proof_id=proof_id.strip(), publication=tenant, fold_count=folds, dry_run=not apply, model_identity=decision_model_identity(plan) if apply else None)
            reports[story_type] = report
            if apply:
                store_proof(snapshots, proof_uri(plan.s3_prefix), report)
        finally:
            shutil.rmtree(scratch, ignore_errors=True)
    if options.get("json"):
        print(json.dumps(reports, indent=2, sort_keys=True))
        return
    if not reports:
        print("stories\tquality\tprove\tnothing\tno Story of that type has been rated three to five stars by a person")
    for story_type, report in reports.items():
        result = report["result"]
        print(f"stories\tquality\tprove\t{story_type}\t{result['status']}\tlabels\t{json.dumps(result['labelCounts'], sort_keys=True)}\t{result['reason'] or ''}")
        taught = result.get("withTeaching") or {}
        if taught:
            print(f"stories\tquality\tprove\t{story_type}\tagreement\t{taught['correct']}/{taught['decided']}\t{taught['agreement']}\tmajority\t{result['majorityAnswerRate']}")
            for section, row in sorted((result.get("bySection") or {}).items()):
                print(f"stories\tquality\tprove\t{story_type}\tsection\t{section}\t{row['agreed']}/{row['decided']}\t{row['agreement']}")
    if apply:
        for story_type in reports:
            print(f"stories\tquality\tprove\t{story_type}\tsaved\t{proof_uri(quality_plan(tenant_id=tenant, bucket=bucket, story_type=story_type, local_path='-').s3_prefix)}")
