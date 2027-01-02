"""A Reference accepted on any site is given its Section by that site's own cyclotron, once, woken by the accept (docs/reference-auto-section.md, PPY-fa51b5).

This is shared engine logic, not per-site code. One agent (``agent_definitions/core/section.yaml``, procedure ``assign_section``) listens to the Reference change
feed's ``accepted`` change on every site. The wake names one Reference. The run reads that Reference, asks the site cyclotron's section selector about it once and, when
the selector's confidence is at or above the threshold learned from the site's approved Section proof, sets the Section through the site function's automatic lane. What
a site has is configuration and data only: its ``NewsroomSection`` records, its rung, its proof and its cyclotron store. All of it is found, never typed:

* the Sections are the site's ``NewsroomSection`` records (read through the enabled-status index);
* the cyclotron's id, its store snapshot and the approved proof live in the site's bucket, under ``tenants/<tenant>/site/cyclotron/``;
* the decision model, optimizer and review program are the engine's defaults for the relevance cyclotron (``normalize_relevance_cyclotron_config``);
* the doctrine only fingerprints a decision's provenance and the selector's rubrics come from the Sections, so the run takes none.

A site that lacks something the engine needs (no proof, too few human Section choices, no taught store, a Section list that changed since the store was taught) gets a
run that ends ``nothing`` with a plain reason naming the gap. There is no fixed confidence, no per-site path and no fallback.

The run does no work that grows with the number of References: it reads one Reference, the Sections, the proof and the store snapshot, and decides once. It does not
read the accepted partition, keep a watermark or teach from every labelled Reference (the sweep's job, here done by ``references teach-site-sections``).

The selector's choice is set only when the closest editor-filed References agree with it too (``reference_neighbours``, PPY-f41e27); where they cannot be asked the run says so and the
threshold alone decides, as before.

A person's choice always wins: a Reference whose Section a person set or cleared is left alone (``site_auto_section.person_owns_section``), and the site function
refuses again at the write if a person got there first.

Specs: ``features_backend/references/section-on-accept.feature``.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from .site_auto_section import (AutoSectionResult, auto_section_phase, calibration_from_proof, why_not_eligible, _selector_id)

RESPONSIBILITY = "section"
OPERATION = "references_section_assign"
ACCEPTED, REFERENCE = "accepted", "Reference"
PROOF_NAME = "section-proof.json"

# Why a run ends ``nothing``: the codes a person reads on Today and in the run record.
NOT_FOUND = "not_found"
NOT_ELIGIBLE = "not_eligible"            # the Reference is not current, not accepted, or a person owns its Section (the reason is appended)
DISABLED = "disabled"
FEWER_THAN_TWO_SECTIONS = "fewer_than_two_sections"
NO_LEARNED_THRESHOLD = "no_learned_threshold"
NO_STORE = "no_store"
STORE_OUT_OF_DATE = "store_out_of_date"
BELOW_THRESHOLD = "below_threshold"
NEIGHBOURS_DISAGREE = "neighbours_disagree"   # the selector cleared its threshold but the closest editor-filed References do not agree with it: left for an editor
UNCHANGED = "unchanged"
PERSON_OWNS = "person_owns_section"
SET, PROPOSED = "set", "proposed"


class SectionError(Exception):
    """The run cannot do its work, so it fails: the message says why."""


def site_prefix(bucket: str, tenant_id: str) -> str:
    """Where the site's cyclotron keeps its store snapshot and its approved Section proof: its own bucket, under its tenant."""
    return f"s3://{bucket}/tenants/{tenant_id}/site/cyclotron"


def cyclotron_id(tenant_id: str) -> str:
    return f"site-sections-{tenant_id}"


def derived_steering(*, tenant_id: str, bucket: str, local_path: str, optimizer: bool = True, corpus_key: str | None = None) -> dict[str, Any]:
    """The steering the engine runs a site's cyclotron with, derived from the site's identity and nothing typed.

    The relevance block holds only the engine's defaults (the decision model, the optimizer, the review program); the site block names the cyclotron, its store in the
    site's bucket and the approved proof beside it. ``local_path`` is the scratch directory of this one run. The optimizer (which improves a rubric from reviews) is
    needed only to teach the store; a run that decides one Reference asks for none.
    """
    from .relevance_cyclotron import normalize_relevance_cyclotron_config
    from .site_cyclotron import normalize_site_cyclotron_config

    prefix = site_prefix(bucket, tenant_id)
    relevance = normalize_relevance_cyclotron_config({"cyclotronId": f"relevance-{tenant_id}", **({} if optimizer else {"optimizer": None})})
    site = normalize_site_cyclotron_config({"cyclotronId": cyclotron_id(tenant_id), "store": {"localPath": local_path, "s3Prefix": prefix},
                                            "autoSection": {"proofPath": f"{prefix}/{PROOF_NAME}"}}, relevance)
    corpus = {"corpusKey": corpus_key, "classifierId": "section"} if corpus_key else {"corpusKey": None, "classifierId": None}
    return {"publication": {"name": tenant_id}, "canonicalTopicSet": corpus, "corpora": [{"key": corpus_key, "role": "canonical"}] if corpus_key else [],
            "relevanceCyclotron": relevance, "siteCyclotron": site}


def now_text() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


@dataclass
class Services:
    """Everything the run reaches outside itself for. A test replaces each one; the run never reaches the network from inside this module otherwise."""
    client: Any
    sections: Callable[[], Sequence[Mapping[str, Any]]]
    snapshots: Any = None          # the bucket's snapshot store (S3SnapshotStore); proof and store are read through it
    neighbours: Callable[[Mapping[str, Any]], Mapping[str, Any]] | None = None   # what a Reference's closest editor-filed neighbours chose (reference_neighbours); None: not asked
    model: Any = None              # the decision model; None means the engine's configured one, from the environment
    optimizer: Any = None
    now: Callable[[], str] = now_text
    worker: str = "section-agent"


@dataclass(frozen=True)
class Wake:
    reference: str


def section_wake(given: Mapping[str, Any] | None) -> Wake:
    """Reads the wake's input. A change the definition does not listen for is refused: a definition that names one is mistaken, and nothing is guessed."""
    given = given or {}
    if given.get("change") == ACCEPTED and given.get("subjectKind") == REFERENCE and given.get("subjectId"):
        return Wake(str(given["subjectId"]))
    raise SectionError(f"The section agent wakes only when a Reference is accepted; this wake is {given.get('change')!r} about {given.get('subjectKind')!r} "
                       f"({given.get('what')!r}).")


TYPESAFE_KEY_PARAMETER = "/papyrus/shared/typesafe-api-key"   # the one shared SecureString every routed site's decision model reads (infra/monitoring/papyrus-monitoring.yaml)


def decision_model_key(environ: Mapping[str, str], *, ssm: Any = None) -> str:
    """The decision model's key (TYPESAFE_API_KEY): the process's own, else the shared SecureString the runner may read. Missing is a failed run, never a quieter one."""
    key = str(environ.get("TYPESAFE_API_KEY") or "").strip()
    if key:
        return key
    parameter = str(environ.get("PAPYRUS_TYPESAFE_KEY_PARAMETER") or TYPESAFE_KEY_PARAMETER)
    try:
        if ssm is None:
            import boto3

            ssm = boto3.client("ssm")
        key = str(ssm.get_parameter(Name=parameter, WithDecryption=True)["Parameter"]["Value"]).strip()
    except Exception as error:  # noqa: BLE001 - the run fails and says why
        raise SectionError(f"The decision model's key could not be read from {parameter} ({type(error).__name__}), so no Section can be decided.") from error
    if not key:
        raise SectionError(f"The decision model's key at {parameter} is empty, so no Section can be decided.")
    return key


def default_services(environ: Mapping[str, str]) -> Services:
    from .graphql_authoring import create_authoring_client
    from .reference_section import sections_of
    from .relevance_sweep import S3SnapshotStore

    os.environ["TYPESAFE_API_KEY"] = decision_model_key(environ)   # read by the Jev decision model from the environment, as the CLI's is
    client, _ = create_authoring_client()
    from .reference_neighbours import remote_section_neighbours

    return Services(client, lambda: [{**row, "enabled": row.get("enabled") is not False and row.get("enabledStatus") != "disabled"} for row in sections_of(client)],
                    snapshots=S3SnapshotStore(), neighbours=remote_section_neighbours(client))


def site_identity(environ: Mapping[str, str]) -> tuple[str, str]:
    """The site's tenant id and bucket, which the runner names in the run's environment. A run without them has no site to find a store in."""
    tenant, bucket = str(environ.get("PAPYRUS_TENANT_ID") or "").strip(), str(environ.get("PAPYRUS_SITE_BUCKET") or "").strip()
    if not (tenant and bucket):
        raise SectionError("The run names no site: PAPYRUS_TENANT_ID and PAPYRUS_SITE_BUCKET are the runner's, and without them there is no store or proof to find.")
    return tenant, bucket


def decide_one(services: Services, steering: Mapping[str, Any], reference_token: str, *, may_write: bool) -> dict[str, Any]:
    """Decide one accepted Reference's Section. Returns ``{"outcome": "nothing"|"acted", "reason": <code>, "detail": <words>, ...}``.

    ``may_write`` False (the site's rung does not allow the write) decides in a throwaway copy of the store and writes nothing: it reports what it would set.
    """
    from .reference_section import read_reference
    from .relevance_sweep import SNAPSHOT_NAME, SweepResult
    from .relevance_cyclotron import decision_model_identity
    from .site_classifier_set import plan_site_classifier_set
    from .site_cyclotron import build_site_cyclotron, enabled_sections_in_order
    from .site_sweep import _stored_site_specs, opened_site_cyclotron

    client = services.client
    try:
        reference = read_reference(client, reference_token)
    except ValueError:
        return {"outcome": "nothing", "reason": NOT_FOUND, "detail": f"Reference {reference_token} was not found."}
    blocked = why_not_eligible(reference)
    if blocked:
        code = PERSON_OWNS if blocked.startswith("a person") else NOT_ELIGIBLE
        return {"outcome": "nothing", "reason": code, "detail": f"Left alone: {blocked}.", "reference": reference_token}
    policy = steering["siteCyclotron"]["autoSection"]
    if not policy.get("enabled", True) or not steering["siteCyclotron"]["enabled"]:
        return {"outcome": "nothing", "reason": DISABLED, "detail": "Automatic Sections are switched off for this site."}
    sections = list(services.sections())
    enabled = enabled_sections_in_order(sections)
    if len(enabled) < 2:
        return {"outcome": "nothing", "reason": FEWER_THAN_TWO_SECTIONS, "detail": f"The site has {len(enabled)} enabled Section; choosing needs at least two."}
    plan = build_site_cyclotron(steering, sections)
    snapshots = services.snapshots
    proof = _read_proof(snapshots, policy.get("proofPath"))
    learned = calibration_from_proof(proof, model_identity=decision_model_identity(plan) if services.model is None else getattr(services.model, "model_identity", None),
                                     precision=policy.get("precision", 0.9), selector_id=_selector_id(sections))
    if learned.get("threshold") is None:
        return {"outcome": "nothing", "reason": NO_LEARNED_THRESHOLD, "detail": f"No Section is set: {learned['reason']}", "calibration": learned}
    snapshot_uri = f"{plan.s3_prefix.rstrip('/')}/{SNAPSHOT_NAME}"
    stored = _stored_site_specs(Path(plan.local_path), snapshots, snapshot_uri)
    if stored is None:
        return {"outcome": "nothing", "reason": NO_STORE, "detail": "The site's cyclotron has no taught store yet: run `papyrus references teach-site-sections`.", "calibration": learned}
    if not plan_site_classifier_set(stored, plan.definition.classifiers).unchanged:
        return {"outcome": "nothing", "reason": STORE_OUT_OF_DATE, "calibration": learned,
                "detail": "The site's Sections changed since its cyclotron was taught: run `papyrus references teach-site-sections`."}
    result = AutoSectionResult(dry_run=not may_write, scope="one")
    result.calibration = learned
    enabled_ids = [str(section["id"]) for section in enabled]
    with opened_site_cyclotron(client, plan, steering, sections, [], corpus_id=str(reference.get("corpusId") or ""), enabled_section_ids=enabled_ids,
                               set_plan=plan_site_classifier_set(stored, plan.definition.classifiers), worker=services.worker, model=services.model,
                               optimizer=services.optimizer, snapshots=snapshots, now=services.now, result=SweepResult(applied=may_write),
                               scratch=not may_write, teach=False) as site:
        auto_section_phase(client, site, plan, references=[reference], learned=learned, sections=sections, result=result, now=services.now, decisions_allowed=None,
                           neighbours=services.neighbours)
    proposal = result.proposals[0] if result.proposals else None
    base = {"reference": reference_token, "calibration": learned, "warnings": result.warnings, "proposal": proposal,
            "neighbourCheck": (proposal or {}).get("neighbourCheck")}
    if proposal is None:
        return {**base, "outcome": "nothing", "reason": NOT_FOUND, "detail": "; ".join(result.warnings) or "The selector gave no answer."}
    action = proposal["action"]
    if action == "set":
        return {**base, "outcome": "acted", "reason": SET if may_write else PROPOSED, "section": proposal["sectionId"], "detail": proposal["reason"]}
    if action == "skipped":
        return {**base, "outcome": "nothing", "reason": PERSON_OWNS, "detail": proposal["reason"]}
    if action == "unchanged":
        return {**base, "outcome": "nothing", "reason": UNCHANGED, "detail": "Its Section already follows this decision."}
    check = proposal.get("neighbourCheck")
    if check and check["available"] and not check["passes"]:
        return {**base, "outcome": "nothing", "reason": NEIGHBOURS_DISAGREE, "detail": proposal["reason"]}
    return {**base, "outcome": "nothing", "reason": BELOW_THRESHOLD, "detail": proposal["reason"]}


def _read_proof(snapshots: Any, location: str | None) -> dict[str, Any] | None:
    """The site's approved Section proof from its bucket, or None when it has none."""
    if not location:
        return None
    with tempfile.TemporaryDirectory() as scratch:
        path = os.path.join(scratch, PROOF_NAME)
        if not snapshots.download(location, Path(path)):
            return None
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)


def assign_section(environ: Mapping[str, str] | None = None, services: Services | None = None, wake: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Do one wake's work: decide the accepted Reference the wake names and, where the site's rung allows it, set its Section. Returns the procedure's result with
    ``run_outcome`` and ``run_outcome_reason`` for the runner."""
    from . import agent_run_writes
    from .agent_gate import GateRun
    from .agent_gate.run_context import from_environment
    from .rating_agent import compact_record

    environment = os.environ if environ is None else environ
    run = from_environment(environment)
    if run is None or run.responsibility != RESPONSIBILITY:
        raise SectionError("The section agent runs only on an agent's wake, adopted as the responsibility \"section\": it needs the policy the runner read for the run.")
    woken = section_wake(wake)
    tenant, bucket = site_identity(environment)
    services = services or default_services(environment)
    gate_run = GateRun(run.policy, run.responsibility, run.run_id)
    may_write = gate_run.ask(OPERATION).allowed
    scratch = tempfile.mkdtemp(prefix="site-cyclotron-")
    try:
        steering = derived_steering(tenant_id=tenant, bucket=bucket, local_path=os.path.join(scratch, "store"), optimizer=False)
        from .agent_gate.door_client import writing_for

        if may_write:
            with writing_for(OPERATION):   # the Reference's Section is written through the site's gated write door
                answer = decide_one(services, steering, woken.reference, may_write=may_write)
        else:
            answer = decide_one(services, steering, woken.reference, may_write=may_write)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    rung = next((item.rung for item in gate_run.answers if item.rung), None)
    if answer.get("reason") == SET:
        gate_run.wrote(OPERATION, {"reference": woken.reference}, {"id": woken.reference})
    elif answer.get("reason") == PROPOSED and not may_write:
        gate_run.would(OPERATION, {"reference": woken.reference})   # the dry run: what the rung would have let it write, by name and id
    result = {"rung": rung, "reference": woken.reference, "mayWrite": may_write, "outcome": answer["outcome"], "reason": answer["reason"], "section": answer.get("section"),
              "detail": answer.get("detail"), "calibration": answer.get("calibration"), "proposal": answer.get("proposal"), "neighbourCheck": answer.get("neighbourCheck"), "warnings": answer.get("warnings") or [],
              "gate_answers": compact_record(gate_run), agent_run_writes.KEY: gate_run.writes, agent_run_writes.WOULD_DO_KEY: gate_run.would_do}
    summary = {SET: f"Set the Section of Reference {woken.reference} to {answer.get('section')} (rung {rung}).",
               PROPOSED: f"Would set the Section of Reference {woken.reference} to {answer.get('section')}; the rung ({rung}) does not let the agent write it."
               }.get(answer["reason"]) or f"Reference {woken.reference}: no Section set ({answer['reason'].replace('_', ' ')}). {answer.get('detail') or ''}".strip()
    return {**result, "summary": summary, "run_outcome": answer["outcome"], "run_outcome_reason": answer["reason"]}


# --- the setup the engine's run depends on: teach the store, prove the Sections ----------------------------------------------------------------------


def teach_site(services: Services, steering: Mapping[str, Any], *, corpus_id: str) -> dict[str, Any]:
    """Open the site's cyclotron, teach it from every Section choice a person made and save its store to the site's bucket. One pass, done by a person when the
    site is set up or its Sections change; the per-accept run opens the saved store as it is."""
    from .relevance_sweep import SNAPSHOT_NAME, SweepResult
    from .site_classifier_set import plan_site_classifier_set
    from .site_cyclotron import build_site_cyclotron, enabled_sections_in_order
    from .site_sweep import _stored_site_specs, opened_site_cyclotron

    sections = list(services.sections())
    plan = build_site_cyclotron(steering, sections)
    enabled_ids = [str(section["id"]) for section in enabled_sections_in_order(sections)]
    snapshot_uri = f"{plan.s3_prefix.rstrip('/')}/{SNAPSHOT_NAME}"
    set_plan = plan_site_classifier_set(_stored_site_specs(Path(plan.local_path), services.snapshots, snapshot_uri), plan.definition.classifiers)
    result = SweepResult(applied=True)
    with opened_site_cyclotron(services.client, plan, steering, sections, [], corpus_id=corpus_id, enabled_section_ids=enabled_ids, set_plan=set_plan,
                               worker=services.worker, model=services.model, optimizer=services.optimizer, snapshots=services.snapshots, now=services.now,
                               result=result):
        pass
    return {"sections": len(enabled_ids), "taughtFromChoices": result.reviews, "primed": result.primed_from_human_reviews, "warnings": result.warnings,
            "store": snapshot_uri}


def store_proof(snapshots: Any, steering: Mapping[str, Any], report: Mapping[str, Any]) -> str:
    """Save a Section proof report where the engine reads the site's approved proof."""
    location = steering["siteCyclotron"]["autoSection"]["proofPath"]
    with tempfile.TemporaryDirectory() as scratch:
        path = os.path.join(scratch, PROOF_NAME)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(report, handle, indent=2, ensure_ascii=False)
        snapshots.upload(Path(path), location)
    return location


# --- the commands a person (or an agent in a person's session) runs to set a site up ----------------------------------------------------------------


def cli_site(options: Mapping[str, Any]) -> tuple[str, str]:
    """The signed-in site's tenant id and bucket, as the runner would name them: from the options, else from what the site publishes about itself."""
    from .media_store import configured_media_bucket
    from .tenancy import tenant_id_from_options

    tenant = tenant_id_from_options(dict(options))
    bucket = configured_media_bucket(options.get("bucket") if isinstance(options.get("bucket"), str) else None)
    if not tenant or not bucket:
        raise ValueError("The site's tenant id and bucket could not be found: sign in to the site (papyrus login) or pass --tenant and --bucket.")
    return tenant, bucket


def cli_steering(options: Mapping[str, Any], *, optimizer: bool) -> tuple[dict[str, Any], str, str, str]:
    """The derived steering for the signed-in site, and its tenant, bucket and corpus id. ``--corpus-key`` names the corpus whose References are read."""
    from .ids import knowledge_corpus_id

    corpus_key = options.get("corpus-key")
    if not isinstance(corpus_key, str) or not corpus_key.strip():
        raise ValueError("--corpus-key <key> names the corpus whose References are read (for example ai-ml-research).")
    tenant, bucket = cli_site(options)
    steering = derived_steering(tenant_id=tenant, bucket=bucket, local_path=tempfile.mkdtemp(prefix="site-cyclotron-"), optimizer=optimizer, corpus_key=corpus_key.strip())
    return steering, tenant, bucket, knowledge_corpus_id({"key": corpus_key.strip()})


def cli_services() -> Services:
    from .graphql_authoring import create_authoring_client
    from .reference_section import sections_of
    from .relevance_sweep import S3SnapshotStore
    import socket

    client, _ = create_authoring_client()
    return Services(client, lambda: [{**row, "enabled": row.get("enabled") is not False and row.get("enabledStatus") != "disabled"} for row in sections_of(client)],
                    snapshots=S3SnapshotStore(), worker=f"{socket.gethostname()}:{os.getpid()}")


def references_teach_site_sections(flags: list[str]) -> None:
    """papyrus references teach-site-sections --corpus-key <key> [--tenant <id>] [--bucket <name>] [--json]

    Teach the site's cyclotron from every Section choice a person made and save its store to the site's bucket, where the section agent reads it. Run it when a site is
    set up and again when its Sections change (the agent says store_out_of_date when they have). The Sections are the site's NewsroomSection records.
    """
    from .options import parse_options

    options = parse_options(flags)
    steering, _tenant, _bucket, corpus_id = cli_steering(options, optimizer=True)
    result = teach_site(cli_services(), steering, corpus_id=corpus_id)
    if options.get("json"):
        print(json.dumps(result, indent=2, sort_keys=True))
        return
    print(f"references\tteach-site-sections\tsections\t{result['sections']}\treviewed\t{result['taughtFromChoices']}\tprimed\t{result['primed']}\tstore\t{result['store']}")
    for warning in result["warnings"]:
        print(f"references\tteach-site-sections\twarning\t{warning}")
