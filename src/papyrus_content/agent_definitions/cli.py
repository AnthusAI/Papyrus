"""``papyrus agents``: ``validate`` checks a folder of agent definition files with no network, no sign-in and no model (slice D1, PPY-68abaa);
``apply`` applies the definitions to a site as its deploy does (slice D2, PPY-df3e74, ``release.py``); ``schedules`` makes the site's schedule group
agree with the applied definitions (slice C1, PPY-2a53cd, ``schedules.py``).

``evidence`` shows what a person sees before raising a rung (slice E6, PPY-994ff6, ``agent_evidence.py``; the rating agent's agreement, slice L4, ``rating_agreement.py``). ``procedures set-rung`` is a registered command (``mcp_automation_commands.procedure_set_rung``). ``set-budget`` sets the site's AI budget
and releases the paid wakes that waited for it (slice G2, PPY-9376f8, ``spend_stop.py``). ``pause``, ``resume``, ``pauses``, ``wake`` and ``redirect`` are rows of the one
operation table (group ``agents``; ``agent_poke_in.py``), run by the table's adapter so the newsroom and the command line share their names and answers.
Later slices add the other ``papyrus agents`` commands (redirect, undo, runbook, explain) to this group.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import TextIO

from papyrus_content.actor_identity import actor_kind
from papyrus_content.images.cli import ERROR_EXIT_CODE
from papyrus_content.images.handlers import error_envelope
from papyrus_content.site_tenancy import policy_owner_of_client

from .. import agent_listeners as listeners
from .. import site_origin as public_origin
from .. import site_runtime_record
from . import definition, release, schedules

GROUP = "agents"
HOSTED_BUCKET_ENV = "PAPYRUS_SITE_BUCKET"   # set on the hosted tools function only (amplify/mcp-tools/system-read-access.ts)
PREVIEWS = {"agents_undo": "agents_run_writes"}   # `--dry-run` of an undo lists what the run wrote instead of changing anything
VALIDATE_USAGE = ("Usage: papyrus procedures validate-definitions --dir DIR [--core DIR]\n"
                  "  Check the agent definition files in DIR (one <id>.yaml each) with no network and no model. A site's files may extend the engine's core\n"
                  "  definitions (or those in --core) with instructions and must-never rules; nothing else may change and no rule may be removed.\n"
                  "  Exits 0 when every definition is valid and 2 when any is refused, naming each problem by definition and line.")


APPLY_USAGE = ("Usage: papyrus procedures apply-definitions [--dir DIR] [--core DIR] [--root DIR] [--site-registry FILE] [--dry-run | --check]\n"
               "  Apply the agent definitions to the site as its deploy does, after the procedures are registered. It first checks every definition as\n"
               "  `papyrus procedures validate-definitions` does and that each names a registered procedure, and stops with a plain error before any write when one does not.\n"
               "  Each definition becomes the registered copy on an automation named for it (created disabled when the site has none; the same digest writes\n"
               "  nothing, a changed one writes the next version); a definition gone from Git is retired, disabled and given no schedule, its history kept.\n"
               "  It never writes the agent policy document and never adopts an automation: a new agent arrives at the rung off.\n"
               f"  --dir is the site's folder of definitions (default ./{release.SITE_FOLDER} under --root, when it exists; the core definitions alone otherwise);\n"
               "  --root is the site's checkout (default the current folder), where papyrus-site-procedures.json is read. --dry-run reads the site and says what\n"
               "  would change; --check also exits 2 when anything differs from Git. Run it as the operator (PAPYRUS_GRAPHQL_AUTH=iam).")


UNTENANTED_LISTENERS = ("The site has no tenant, so no change feed reads a listener index and none is written. Agents woken by a schedule (the cleanup agent) are not affected; "
                        "agents that listen for changes need the feed, which a site with no tenant does not have yet (PPY-12e3ce).")
LISTENERS_USAGE = ("Usage: papyrus procedures write-listeners [--dir DIR] [--core DIR] [--root DIR] [--dry-run | --check]\n"
                   "  Write the site's listener index: one small document, derived from the agent definitions in Git, that says which agents listen for which\n"
                   "  change (slice B2, PPY-8a374e). The Item change feed reads it to put a wake on the queue for each agent that listens, so it never lists the\n"
                   "  Automation table or any other. It is run by the deploy right after `papyrus procedures sync-schedules`; the same definitions write nothing, a changed set\n"
                   "  writes the next version. It holds no rung, pause or budget (those are the agent policy). --dir, --core and --root are as for `papyrus procedures apply-definitions`.\n"
                   "  --dry-run reads and says what would change; --check also exits 2 when the index differs. Run it as the operator (PAPYRUS_GRAPHQL_AUTH=iam).")
#: The admin group reads the site documents and writes none of them (PPY-1ea28b), so a signed-in session is refused before anything is read or written.
LISTENERS_WRITTEN_BY_THE_DEPLOY = ("A signed-in session reads the listener index but cannot write it: the admin group holds no write on the site documents. "
                                   "The deploy writes it as its own role (PAPYRUS_GRAPHQL_AUTH=iam papyrus procedures write-listeners); --dry-run and --check read it here.")


SCHEDULES_USAGE = ("Usage: papyrus procedures sync-schedules --brand BRAND [--entry NAME [--as-if-enabled]] [--dry-run | --check]\n"
                   "  Make the site's EventBridge Scheduler group (papyrus-<site>-agent-schedules) agree with the agents' registered definitions, as the deploy does\n"
                   "  right after `papyrus procedures apply-definitions`. Each agent that names a schedule, is not retired and is switched on gets one entry named agent-<id>: the\n"
                   "  definition's cron expression in its time zone, with the site's wake queue as its only target. An entry that no agent names is deleted. A timer\n"
                   "  only raises a wake; the run that follows re-checks the policy and the pause. Entries whose names do not start agent- are never touched.\n"
                   "  --brand is the site's brand id (the name the wake queue is built from; --site names a signed-in site, so it is not used here). The agent must name its router publication\n"
                   "  (papyrus procedures update-automation <id> --monitor M --publication P). --dry-run reads and says what would change, and for each entry that would be\n"
                   "  updated, each field that would change from what to what; --check also exits 2 when anything differs. --entry NAME limits all of it to one entry (an entry's name\n"
                   "  as the group holds it, such as agent-list-daily, or an agent's id): only that entry is created, updated or deleted, and a problem of another entry does not stop it. --as-if-enabled (with --entry and --dry-run or --check) counts that agent as switched on, so the preview says what switching\n"
                   "  it on would create, or what would refuse it. A write that would erase the site's public address or URL settings from a stored wake (this shell lacks the build's environment) is refused.\n"
                   "  Before the schedules it writes the site's record for the shared procedure runner, the SSM parameter /papyrus/sites/<site>/runtime: the site's endpoint, tenant, bucket and\n"
                   "  the names of its key parameters, never a key. The runner takes where a site is from this record and refuses a wake that disagrees with it. --dry-run says what would change in it; --entry leaves it alone.\n"
                   "   Run it as the operator (PAPYRUS_GRAPHQL_AUTH=iam); running it again with nothing changed writes nothing.")


SET_BUDGET_USAGE = ("Usage: papyrus --site SITE procedures set-budget --amount USD --period day|week|month --reason TEXT [--apply]\n"
                    "  Set the site's AI budget: what paid agent work may spend in each cycle (a day, a week from Monday, or a month, in UTC). At the budget a paid wake\n"
                    "  does not run: its run record waits for the next cycle and one flag a cycle tells the admins; free checks, reading, editing and serving continue.\n"
                    "  Admin only: a person or an agent in an admin's session. A dry run unless --apply: it prints\n"
                    "  the budget before and after, the version it would be and the wakes that wait now, and writes nothing. --apply saves it as a new version of the\n"
                    "  agent policy (who, when and why; signed in, the site's agent-policy function saves it) and then puts every waiting wake back on the site's queue, oldest first; each re-checks the new budget when it\n"
                    "  arrives, so a budget still too small leaves it waiting. Releasing the wakes needs the operator's AWS credentials for the site's wake queue.\n"
                    "Usage: papyrus --site SITE procedures set-budget --agent RESPONSIBILITY --per-run USD --reason TEXT [--apply]\n"
                    "  Set one agent's budget for a single run (RESPONSIBILITY is the agent's key in the agent policy, as the spend ledger names it). A run over it is never\n"
                    "  stopped: it raises one flag with the figures, as a run far above the agent's own cost history does. Admin only, a person or an agent in an admin's session; a dry run unless --apply.")


def route_tree() -> dict:
    from papyrus_content.images import cli as images_cli

    return {"validate": {}, "apply": {}, "schedules": {}, "listeners": {}, "set-budget": {}, **images_cli.route_tree(GROUP)}


def usage_for(words: list[str]) -> str | None:
    from papyrus_content.images import cli as images_cli

    return {"validate": VALIDATE_USAGE, "apply": APPLY_USAGE, "schedules": SCHEDULES_USAGE, "listeners": LISTENERS_USAGE,
            "set-budget": SET_BUDGET_USAGE}.get(" ".join(words)) or images_cli.usage_for(words, GROUP)


def validate_command(argv: list[str], stdout: TextIO | None = None) -> int:
    out = stdout or sys.stdout
    if argv in (["--help"], ["-h"]):
        out.write(VALIDATE_USAGE + "\n")
        return 0

    def finish(envelope: dict, code: int) -> int:
        out.write(json.dumps(envelope, indent=2) + "\n")
        return code

    directory, core, rest = None, None, list(argv)
    while rest:
        word = rest.pop(0)
        if word in ("--dir", "--core") and rest:
            value = rest.pop(0)
            if word == "--dir":
                directory = value
            else:
                core = value
        else:
            return finish(error_envelope("agents_validate", "invalid_input", f"{word} is not a flag of agents validate, or has no value.", details={"path": word}), ERROR_EXIT_CODE)
    if directory is None:
        return finish(error_envelope("agents_validate", "invalid_input", "Give --dir with the definition files.", details={"path": "--dir"}), ERROR_EXIT_CODE)
    loaded = definition.load_sets(Path(directory), Path(core) if core else definition.CORE_DIRECTORY)
    if loaded.problems:
        return finish(error_envelope("agents_validate", "invalid_input", f"The definitions in {directory} are refused; fix them first.",
                                     details={"problems": [problem.as_dict() for problem in loaded.problems]}), ERROR_EXIT_CODE)
    result = {"definitions": [{"id": item.id, "responsibility": item.responsibility, "source": item.source, "extended": item.extended,
                               "operations": item.data["operations"], "mustNever": item.must_never} for item in loaded.definitions]}
    return finish({"ok": True, "op": "agents_validate", "result": result, "warnings": []}, 0)


def _client():
    from papyrus_content.graphql_authoring import create_authoring_client

    return create_authoring_client()[0]


def apply_command(argv: list[str], stdout: TextIO | None = None, client_factory=None) -> int:
    out = stdout or sys.stdout
    if argv in (["--help"], ["-h"]):
        out.write(APPLY_USAGE + "\n")
        return 0

    def finish(envelope: dict, code: int) -> int:
        out.write(json.dumps(envelope, indent=2) + "\n")
        return code

    def refuse(message: str, code: str = "invalid_input", **details) -> int:
        return finish(error_envelope("agents_apply", code, message, details=details), ERROR_EXIT_CODE)

    values: dict[str, str] = {}
    dry_run = check = False
    rest = list(argv)
    while rest:
        word = rest.pop(0)
        if word == "--dry-run":
            dry_run = True
        elif word == "--check":
            check = True
        elif word in ("--dir", "--core", "--root", "--site-registry") and rest:
            values[word] = rest.pop(0)
        else:
            return refuse(f"{word} is not a flag of agents apply, or has no value.", path=word)
    if dry_run and check:
        return refuse("agents apply takes --check or --dry-run, not both: both read only, --check also fails on a difference.")
    root = Path(values.get("--root", "."))
    site_folder = Path(values["--dir"]) if "--dir" in values else root / release.SITE_FOLDER
    if "--dir" in values and not site_folder.is_dir():
        return refuse(f"The folder of definitions {site_folder} is not there.", path="--dir")
    registry = Path(values["--site-registry"]) if "--site-registry" in values else root / "papyrus-site-procedures.json"
    if "--site-registry" not in values and not registry.is_file():
        registry = None
    core = Path(values["--core"]) if "--core" in values else definition.CORE_DIRECTORY
    try:
        definitions = release.load(site_folder if site_folder.is_dir() else None, core)
        procedures = release.known_procedures(registry)
        client = (client_factory or _client)()
        if check:
            results, action = release.check_drift(client, definitions, procedures), "check"
        else:
            results, action = release.apply_release(client, definitions, procedures, apply=not dry_run), "dry-run" if dry_run else "apply"
    except release.ReleaseDriftError as error:
        return refuse(str(error), "constraint_conflict")
    except release.ReleaseError as error:
        return refuse(str(error))
    return finish({"ok": True, "op": "agents_apply", "result": {"action": action, "definitions": results}, "warnings": []}, 0)


def _aws_clients():
    import boto3   # the operator's environment and the build's both provide it

    return boto3.client("sqs"), boto3.client("scheduler")


def _parameter_store():
    import boto3   # the operator's environment and the build's both provide it

    return boto3.client("ssm")


def _story_urls(environ) -> dict | None:
    """The site's URL settings for the wake of each schedule: those the function was handed, or, in the deploy's build, the ``urls`` of the checkout's own projection.json. Without them a
    scheduled run cannot name a Story's page."""
    from papyrus_content.story_types import site_urls

    return public_origin.urls_from_environment(environ) or site_urls(environ) or None


def schedules_command(argv: list[str], stdout: TextIO | None = None, client_factory=None, aws_factory=None, reader_factory=None, site_store_factory=None, parameters_factory=None) -> int:
    out = stdout or sys.stdout
    if argv in (["--help"], ["-h"]):
        out.write(SCHEDULES_USAGE + "\n")
        return 0

    def finish(envelope: dict, code: int) -> int:
        out.write(json.dumps(envelope, indent=2) + "\n")
        return code

    def refuse(message: str, code: str = "invalid_input", **details) -> int:
        return finish(error_envelope("agents_schedules", code, message, details=details), ERROR_EXIT_CODE)

    site, dry_run, check, entry, as_if_enabled, rest = None, False, False, None, False, list(argv)
    while rest:
        word = rest.pop(0)
        if word == "--dry-run":
            dry_run = True
        elif word == "--check":
            check = True
        elif word in ("--brand", "--site") and rest:   # --brand is the word on the command line: --site there names a signed-in site (PPY-50ce3b)
            site = rest.pop(0)
        elif word == "--as-if-enabled":
            as_if_enabled = True
        elif word == "--entry" and rest:
            entry = rest.pop(0)
        else:
            return refuse(f"{word} is not a flag of procedures sync-schedules, or has no value.", path=word)
    if dry_run and check:
        return refuse("agents schedules takes --check or --dry-run, not both: both read only, --check also fails on a difference.")
    if not site:
        return refuse("Give --brand with the site's brand id.", path="--brand")
    if as_if_enabled and not (entry and (dry_run or check)):
        return refuse("--as-if-enabled previews one entry: give --entry NAME with --dry-run or --check.", path="--as-if-enabled")
    try:
        from papyrus_content.automations import monitoring_reader_from_environment
        from papyrus_content.graphql_authoring import AUTOMATION_FIELDS

        client = (client_factory or _client)()
        rows = client.list_tenant_rows("Automation", AUTOMATION_FIELDS)
        lists = _lists_for_site(client, site_store_factory)
        sqs, scheduler = (aws_factory or _aws_clients)()
        reader = (reader_factory or monitoring_reader_from_environment)()
        site_facts, knows_the_backend, warnings = _site_record(site, client, rows, reader)
        site_record = None if entry else site_runtime_record.write_record((parameters_factory or _parameter_store)(), site_facts, apply=not (dry_run or check), knows_the_backend=knows_the_backend)
        result = schedules.reconcile_site(sqs, scheduler, rows, site, reader=reader,
                                          endpoint=_site_endpoint(os.environ), apply=not (dry_run or check), lists=lists,
                                          site_origin=public_origin.from_environment(os.environ), site_urls=_story_urls(os.environ),
                                          deploy_site=_deploy_site(site, os.environ), site_record=site_facts,
                                          only_entry=(entry if entry.startswith(schedules.ENTRY_PREFIX) else schedules.entry_name(entry)) if entry else None, as_if_enabled=as_if_enabled)
    except (schedules.ScheduleError, schedules.CronError, ValueError) as error:
        return refuse(str(error))
    action = "check" if check else "dry-run" if dry_run else "apply"
    if check and site_record and site_record["action"] != "unchanged":
        return refuse(f"The site's record for the procedure runner ({site_record['parameter']}) differs from this deploy. The deploy writes it (papyrus procedures sync-schedules).", "constraint_conflict")
    changed = result["created"] or result["updated"] or result["deleted"]
    if check and result.get("unscheduled"):
        return refuse("These agents cannot be scheduled: " + "; ".join(f"{refused['entry']} ({refused['problem']})" for refused in result["unscheduled"]), "constraint_conflict")
    if check and changed:
        return refuse("The schedule group differs from the definitions: "
                      + "; ".join(f"{name} {word}" for word, names in (("is missing", result["created"]), ("differs", result["updated"]), ("is not named by any definition", result["deleted"])) for name in names)
                      + ". The deploy reconciles them (papyrus procedures sync-schedules).", "constraint_conflict")
    if not result["groupDeployed"]:
        warnings.append(f"The schedule group {result['group']} is not deployed yet, and no agent needs one.")
    warnings += [f"NOT SCHEDULED, {refused['entry']}: {refused['problem']} Its existing schedule entry, if any, was left as it was." for refused in result.get("unscheduled", [])]
    return finish({"ok": True, "op": "agents_schedules", "result": {"action": action, **result, **({"siteRecord": site_record} if site_record else {})}, "warnings": warnings}, 0)


def _site_record(site: str, client, rows: list[dict], reader) -> tuple[dict, bool, list[str]]:
    """The site's record for the shared procedure runner (site_runtime_record.py): where the site is as this deploy knows it, whether the backend's own output says so, and the warnings."""
    from papyrus_content import env
    from papyrus_content.images.round_wake import key_parameters

    try:
        endpoint = env.graphql_endpoint()
    except ValueError:
        endpoint = None
    path = env.amplify_outputs_path()
    outputs = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    backend = site_runtime_record.backend_output(outputs) if env.outputs_belong_to_selection(outputs) else None
    facts = {**_deploy_site(site, os.environ), "appsyncEndpoint": endpoint, site_runtime_record.PROVIDER_KEYS: key_parameters(os.environ)}
    facts["tenantId"] = facts.get("tenantId") or getattr(client, "tenant_id", None)
    record, warnings = site_runtime_record.record_of_deploy(site, facts, output=backend, publications=schedules.router_publications_of_site(reader, rows, site),
                                                         entries_at_the_endpoint=schedules.router_publications_at_endpoint(reader, rows, facts.get("appsyncEndpoint")))
    return record, backend is not None, warnings


def _deploy_site(site: str, environment) -> dict[str, str]:
    """What the site's own deploy knows that a site-wide agent's tick needs: the site's publication id, its endpoint, its tenant and its bucket (the same the site's change feeds are
    given), and the model key parameter when the deploy names one. Nothing here depends on a monitor's router entry."""
    from papyrus_content.env import storage_bucket_from_amplify_outputs

    facts = {"publicationId": site, "appsyncEndpoint": environment.get("PAPYRUS_GRAPHQL_ENDPOINT"), "tenantId": environment.get("PAPYRUS_TENANT_ID"),
             "siteBucket": storage_bucket_from_amplify_outputs(), "openaiKeyParameter": environment.get("PAPYRUS_OPENAI_KEY_PARAMETER"),
             "deployApp": environment.get("AWS_APP_ID"), "deployBranch": environment.get("AWS_BRANCH")}
    return {name: str(value).strip() for name, value in facts.items() if value and str(value).strip()}


def _site_endpoint(environment) -> str | None:
    """The site's GraphQL endpoint as the step's own client reaches it: the deploy's PAPYRUS_GRAPHQL_ENDPOINT, else the site's amplify_outputs.json, so a site whose build
    environment does not set the variable is found the same way as one that does."""
    from papyrus_content.env import graphql_endpoint

    named = (environment.get("PAPYRUS_GRAPHQL_ENDPOINT") or "").strip()
    if named:
        return named
    try:
        return graphql_endpoint() or None
    except ValueError:
        return None


def _deploy_site(site: str, environment) -> dict[str, str]:
    """What the site's own deploy knows that a site-wide agent's tick needs: the site's publication id, its endpoint, its tenant and its bucket (the same the site's change feeds are
    given), and the model key parameter when the deploy names one. Nothing here depends on a monitor's router entry."""
    from papyrus_content.env import storage_bucket_from_amplify_outputs

    facts = {"publicationId": site, "appsyncEndpoint": _site_endpoint(environment), "tenantId": environment.get("PAPYRUS_TENANT_ID"),
             "siteBucket": storage_bucket_from_amplify_outputs(), "openaiKeyParameter": environment.get("PAPYRUS_OPENAI_KEY_PARAMETER"),
             "deployApp": environment.get("AWS_APP_ID"), "deployBranch": environment.get("AWS_BRANCH")}
    named = {name: str(value).strip() for name, value in facts.items() if value and str(value).strip()}
    if "tenantId" not in named:
        named["policyOwner"] = site
    return named


def listeners_command(argv: list[str], stdout: TextIO | None = None, client_factory=None, site_store_factory=None) -> int:
    out = stdout or sys.stdout
    if argv in (["--help"], ["-h"]):
        out.write(LISTENERS_USAGE + "\n")
        return 0

    def finish(envelope: dict, code: int) -> int:
        out.write(json.dumps(envelope, indent=2) + "\n")
        return code

    def refuse(message: str, code: str = "invalid_input", **details) -> int:
        return finish(error_envelope("agents_listeners", code, message, details=details), ERROR_EXIT_CODE)

    values: dict[str, str] = {}
    dry_run = check = False
    rest = list(argv)
    while rest:
        word = rest.pop(0)
        if word == "--dry-run":
            dry_run = True
        elif word == "--check":
            check = True
        elif word in ("--dir", "--core", "--root") and rest:
            values[word] = rest.pop(0)
        else:
            return refuse(f"{word} is not a flag of agents listeners, or has no value.", path=word)
    if dry_run and check:
        return refuse("agents listeners takes --check or --dry-run, not both: both read only, --check also fails on a difference.")
    from papyrus_content.user_auth_mode import user_auth_requested

    if not (dry_run or check) and user_auth_requested():
        return refuse(LISTENERS_WRITTEN_BY_THE_DEPLOY, "not_authorized")
    root = Path(values.get("--root", "."))
    site_folder = Path(values["--dir"]) if "--dir" in values else root / release.SITE_FOLDER
    if "--dir" in values and not site_folder.is_dir():
        return refuse(f"The folder of definitions {site_folder} is not there.", path="--dir")
    core = Path(values["--core"]) if "--core" in values else definition.CORE_DIRECTORY
    try:
        definitions = release.load(site_folder if site_folder.is_dir() else None, core)
        client = (client_factory or _client)()
        tenant_id = getattr(client, "tenant_id", None)
        if not tenant_id:
            # An untenanted site (Shipped, Pilobol.us) has no change feed reading an index: the feed needs PAPYRUS_TENANT_ID to find who listens.
            return finish({"ok": True, "op": "agents_listeners", "result": {"action": "skipped", "index": None},
                           "warnings": [UNTENANTED_LISTENERS]}, 0)
        from papyrus_content.graphql_authoring import AUTOMATION_FIELDS

        automation_ids, unregistered = release.registered_automation_ids(client.list_tenant_rows("Automation", AUTOMATION_FIELDS), definitions)
        result = listeners.publish((site_store_factory or _site_store_for)(client), tenant_id, [item for item in definitions if item.id in automation_ids], actor=release.ACTOR,
                                   apply=not (dry_run or check), automation_ids=automation_ids)
    except release.ReleaseError as error:
        return refuse(str(error))
    except ValueError as error:
        return refuse(str(error))
    if check and result["action"] != "unchanged":
        return refuse(f"The listener index differs from the definitions in Git ({result['action']}). The deploy writes it (papyrus procedures write-listeners).", "constraint_conflict")
    warnings = [f"No automation carries the definition {name} yet, so it is left out of the listener index and nothing wakes it. Apply the definitions (papyrus procedures apply-definitions)." for name in unregistered]
    return finish({"ok": True, "op": "agents_listeners", "result": {"action": "check" if check else "dry-run" if dry_run else "apply", "index": result}, "warnings": warnings}, 0)


def _site_store_for(client):
    """The site store over the site's own catalogue and media bucket: the bucket the site publishes, where the runner reads ``tenants/<tenant>/site/<kind>/``."""
    from papyrus_content.agent_policy.catalogue import SiteCatalogueTable
    from papyrus_content.env import storage_bucket_from_amplify_outputs
    from papyrus_content.site_store import SiteStore
    from papyrus_content.story_images import user_lane_s3_client
    from papyrus_content.user_auth_mode import user_auth_requested

    hosted_bucket = os.environ.get(HOSTED_BUCKET_ENV, "").strip()
    if hosted_bucket:   # the hosted tools function: its own role reads the policy bodies it was granted (tenants/<tenant>/site/agents/), after the caller's token read the catalogue
        import boto3

        return SiteStore(boto3.client("s3"), hosted_bucket, SiteCatalogueTable(client))
    bucket = storage_bucket_from_amplify_outputs()
    if not bucket:
        raise ValueError("The site's media bucket is not known: sign in to the site (papyrus login) so its published bucket is read, or run where its amplify_outputs.json is.")
    if user_auth_requested():
        s3 = user_lane_s3_client()
    else:
        import boto3

        s3 = boto3.client("s3")
    return SiteStore(s3, bucket, SiteCatalogueTable(client))


def changes_go_through_policy_function(client) -> bool:
    """Whether a change to the site's lists or agent policy is sent to the site's agent-policy function, which alone holds the write: on the signed-in command line, and on the hosted tools,
    whose function runs on the AWS lane but whose client holds a person's own token and whose role may only read those documents."""
    from papyrus_content.user_auth_mode import user_auth_requested

    return user_auth_requested() or bool(getattr(client, "person_session", False))


def _policy_function_sender(client):
    def send(request: dict) -> dict:
        request = {"actorKind": actor_kind(), **request}   # recorded with the change; it decides nothing
        answer = client.graphql("mutation AgentPolicyChange($input: AWSJSON) { agentPolicyChange(input: $input) }", {"input": json.dumps(request)})["agentPolicyChange"]
        return json.loads(answer) if isinstance(answer, str) else answer

    return send


def _policy_store_for_site(client):
    from papyrus_content.agent_policy import AgentPolicyStore
    from papyrus_content.agent_policy.remote import RemoteAgentPolicyStore

    site_store = _site_store_for(client)
    if changes_go_through_policy_function(client):
        return RemoteAgentPolicyStore(site_store, _policy_function_sender(client))
    return AgentPolicyStore(site_store)


def list_settings_store_for_site(client):
    """The site's list settings: read from the site store, and wherever the caller is a person (the command line signed in, the hosted tools) every change sent to the site's agent-policy function, which writes with its own role."""
    from papyrus_content.list_cadence.store import ListSettingsStore, RemoteListSettingsStore

    site_store = _site_store_for(client)
    if changes_go_through_policy_function(client):
        return RemoteListSettingsStore(site_store, _policy_function_sender(client))
    return ListSettingsStore(site_store)


def learned_rules_store_for_site(client):
    """The site's learned rules: read from the site store, and wherever the caller is a person (the command line signed in, the hosted tools) every change sent to the site's agent-policy function, which writes with its own role."""
    from papyrus_content.announcements.learned_rules import LearnedRulesStore, RemoteLearnedRulesStore
    from papyrus_content.announcements.records import now_iso

    site_store = _site_store_for(client)
    if changes_go_through_policy_function(client):
        return RemoteLearnedRulesStore(site_store, _policy_function_sender(client), now=now_iso)
    return LearnedRulesStore(site_store, now=now_iso)


def _lists_for_site(client, site_store_for=None) -> dict:
    """The periodic lists of the site (``list_cadence.schedule.wanted``): each is a schedule entry the group must hold. A site that has never saved list settings has none.
    List settings are stored per tenant (``tenants/<tenant>/site/lists/``), so an untenanted site (no tenant: Shipped, Pilobol.us; the client's
    tenant comes from PAPYRUS_TENANT_ID or the tenant the site publishes, as in ``list_tenant_rows``) can hold none and has no list entries."""
    from papyrus_content.list_cadence import schedule as list_schedule
    from papyrus_content.list_cadence.store import ListSettingsStore

    tenant_id = getattr(client, "tenant_id", None)
    if not tenant_id:
        return {}
    # Only each list's cadence, time and zone are read here, which a removed field does not touch: the deploy's schedule reconcile must not stop for a document that still carries one.
    # What decides a Story (the tick, the sends) reads the lists strictly and refuses it until a ``lists update`` has rewritten the document.
    return list_schedule.wanted(ListSettingsStore((site_store_for or _site_store_for)(client)).read(tenant_id, rewriting=True).document)


def set_budget_command(argv: list[str], stdout: TextIO | None = None, client_factory=None, policy_factory=None, caller_factory=None,
                       sender_factory=None) -> int:
    out = stdout or sys.stdout
    if argv in (["--help"], ["-h"]):
        out.write(SET_BUDGET_USAGE + "\n")
        return 0

    def finish(envelope: dict, code: int) -> int:
        out.write(json.dumps(envelope, indent=2) + "\n")
        return code

    def refuse(message: str, code: str = "invalid_input", **details) -> int:
        return finish(error_envelope("agents_set_budget", code, message, details=details), ERROR_EXIT_CODE)

    values: dict[str, str] = {}
    apply = False
    rest = list(argv)
    while rest:
        word = rest.pop(0)
        if word == "--apply":
            apply = True
        elif word in ("--amount", "--period", "--reason", "--agent", "--per-run") and rest:
            values[word] = rest.pop(0)
        else:
            return refuse(f"{word} is not a flag of agents set-budget, or has no value.", path=word)
    if "--agent" in values or "--per-run" in values:
        return set_run_budget(values, apply, finish, refuse, client_factory=client_factory, policy_factory=policy_factory, caller_factory=caller_factory)
    for flag in ("--amount", "--period", "--reason"):
        if not values.get(flag, "").strip():
            return refuse(f"Give {flag}.", path=flag)
    try:
        amount = float(values["--amount"])
    except ValueError:
        return refuse("--amount is a number of US dollars, such as 25.", path="--amount")
    budget = {"amountUsd": int(amount) if amount.is_integer() else amount, "period": values["--period"]}
    from papyrus_content import spend_stop
    from papyrus_content.agent_policy import PolicyError
    from papyrus_content.agent_policy.console_budget import change_budget
    from papyrus_content.images.handlers import Caller
    from papyrus_content.images.profile_handlers import identify_with_operator as identify

    try:
        client = (client_factory or _client)()
        caller = (caller_factory or identify)(client, Caller(kind=actor_kind()))
        tenant_id = policy_owner_of_client(client)
        if not tenant_id:
            return refuse("The site's tenant is not known, and the site's runtime record does not name a policy owner for it either (it is read from the site, never from a flag): "
                          "pass --site, sign in to the site, or run the site's deploy so it writes its record.", path="--site")
        policy = (policy_factory or _policy_store_for_site)(client)

        result = change_budget(policy, tenant_id, caller, budget, values["--reason"], waiting=lambda: [row.get("wakeKey") for row in spend_stop.waiting_runs(client, getattr(client, "tenant_id", None))],
                               apply=apply)
        changed = result["changed"]
        if not apply:
            return finish({"ok": True, "op": "agents_set_budget", "result": result, "warnings": [] if changed else ["The budget is already as asked; nothing would be written."]}, 0)
    except PolicyError as error:
        return refuse(error.message, error.code)
    except ValueError as error:
        return refuse(str(error))
    try:
        result["release"] = spend_stop.release(client, (sender_factory or _wake_sender)(), getattr(client, "tenant_id", None))
    except Exception as error:   # the budget is saved; the waiting wakes still run when the cycle turns, and running this again releases them
        return finish(error_envelope("agents_set_budget", "release_failed",
                                     f"The budget was saved (policy version {result['policyVersion']['after']}), but the waiting wakes could not be put back on the queue "
                                     f"({type(error).__name__}: {error}). They run when the cycle turns; run this command again with the operator's AWS credentials to release them now.",
                                     details={"result": result}), ERROR_EXIT_CODE)
    return finish({"ok": True, "op": "agents_set_budget", "result": result, "warnings": [] if changed else ["The budget is already as asked; nothing was written."]}, 0)


def set_run_budget(values: dict[str, str], apply: bool, finish, refuse, *, client_factory=None, policy_factory=None, caller_factory=None) -> int:
    """``agents set-budget --agent R --per-run USD``: the owner's budget for one run of one agent. It only flags (unusual_cost.py), so nothing waits on it and
    nothing is released."""
    for flag in ("--agent", "--per-run", "--reason"):
        if not values.get(flag, "").strip():
            return refuse(f"Give {flag}.", path=flag)
    if "--amount" in values or "--period" in values:
        return refuse("--per-run sets one agent's budget for a run; --amount and --period set the site's budget. Give one or the other.", path="--per-run")
    try:
        per_run = float(values["--per-run"])
    except ValueError:
        return refuse("--per-run is a number of US dollars, such as 0.25.", path="--per-run")
    responsibility = values["--agent"].strip()
    from papyrus_content.agent_policy import PolicyError
    from papyrus_content.images.handlers import Caller
    from papyrus_content.images.profile_handlers import identify_with_operator as identify

    try:
        client = (client_factory or _client)()
        caller = (caller_factory or identify)(client, Caller(kind=actor_kind()))
        tenant_id = policy_owner_of_client(client)
        if not tenant_id:
            return refuse("The site's tenant is not known, and the site's runtime record does not name a policy owner for it either (it is read from the site, never from a flag): "
                          "pass --site, sign in to the site, or run the site's deploy so it writes its record.", path="--site")
        policy = (policy_factory or _policy_store_for_site)(client)

        def edit(document: dict) -> None:
            document["agents"].setdefault(responsibility, {"rung": "off"})["budgetUsdPerRun"] = per_run

        state, document = policy.prepare(tenant_id, caller, values["--reason"], edit)
        changed = document != state.document
        result = {"action": "apply" if apply else "dry-run", "agent": responsibility, "changed": changed, "applied": False,
                  "budgetUsdPerRun": {"before": (state.document["agents"].get(responsibility) or {}).get("budgetUsdPerRun"), "after": per_run},
                  "policyVersion": {"before": state.version, "after": state.version + 1 if changed else state.version}}
        if apply and changed:
            saved = policy.set_value(tenant_id, caller, "budgetUsdPerRun", per_run, reason=values["--reason"], responsibility=responsibility)
            result.update(applied=True, policyVersion={"before": state.version, "after": saved.version})
    except PolicyError as error:
        return refuse(error.message, error.code)
    except ValueError as error:
        return refuse(str(error))
    warnings = [] if changed else ["The agent's budget per run is already as asked; nothing " + ("was" if apply else "would be") + " written."]
    return finish({"ok": True, "op": "agents_set_budget", "result": result, "warnings": warnings}, 0)


def _wake_sender():
    from papyrus_content.agent_wakes import wake_sender

    return wake_sender()


def command(argv: list[str], stdout: TextIO | None = None) -> int:
    from papyrus_content.images import cli as images_cli

    if argv[:1] and argv[0] in images_cli.route_tree(GROUP):
        return images_cli.command(argv, group=GROUP, stdout=stdout, previews=PREVIEWS)
    if argv[:1] == ["set-budget"]:
        return set_budget_command(argv[1:], stdout)
    if argv[:1] == ["validate"]:
        return validate_command(argv[1:], stdout)
    if argv[:1] == ["apply"]:
        return apply_command(argv[1:], stdout)
    if argv[:1] == ["schedules"]:
        return schedules_command(argv[1:], stdout)
    if argv[:1] == ["listeners"]:
        return listeners_command(argv[1:], stdout)
    out = stdout or sys.stdout
    out.write(json.dumps(error_envelope("agents", "unknown_operation", f"{' '.join(argv) or '(nothing)'} is not an agents command; try: validate, apply, schedules, listeners, set-budget, pause, resume, pauses, wake, redirect, wake-overdue.", details={"command": " ".join(argv)}), indent=2) + "\n")
    return ERROR_EXIT_CODE
