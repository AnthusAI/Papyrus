"""Which agents' work is free: work that calls no paid model, so it starts whatever the site's budget says.

A definition states ``paid``. That it is paid needs no confirming. That it is free is confirmed by one of two things, and until then the agent's runs count as paid:

* **The engine ships it so.** The definition's id is one of the engine's own (``agent_definitions/core``), that file says ``paid: false``, and the automation runs
  that file's procedure.
* **An admin approved it.** The automation's ``freeWorkApproval`` holds the digest of the procedure and definition that were approved. The site's API lets only the
  admin group (and the site's own deploy, by its role) write that field, so a value there is an admin's. A changed procedure or definition no longer matches and
  is approved again: the deploy does it for a site's definitions in Git (``agent_definitions/release.py``), an admin with ``approve`` below.

``counted_as_paid`` lists the automations whose definition says free and that nothing confirms. ``report`` adds what that would mean for the site's budget, from its
recent runs (``usage_impact.py``). Both only read. Signed in, or with ``--auth iam``::

    python -m papyrus_content.agent_policy.free_work [--site <site>] list
    python -m papyrus_content.agent_policy.free_work [--site <site>] report [--json]
    python -m papyrus_content.agent_policy.free_work approve <automation id> [--apply]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from functools import lru_cache
from typing import Any, Mapping

APPROVAL_FIELD = "freeWorkApproval"
MODEL = "Automation"
ENGINE, ADMIN = "engine", "admin"


def definition_of(row: Mapping[str, Any]) -> dict[str, Any] | None:
    definition = row.get("definition")
    if isinstance(definition, str):
        try:
            definition = json.loads(definition)
        except ValueError:
            return None
    return definition if isinstance(definition, dict) else None


def says_free(row: Mapping[str, Any]) -> bool:
    return (definition_of(row) or {}).get("paid") is False


def approval_of(row: Mapping[str, Any]) -> str:
    """What an approval of this automation as it stands is: the digest of the procedure it runs and its definition."""
    subject = json.dumps([row.get("procedureKey"), definition_of(row)], sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "sha256:" + hashlib.sha256(subject.encode("utf-8")).hexdigest()


@lru_cache(maxsize=1)
def _free_engine_procedures() -> dict[str, str]:
    from ..agent_definitions.definition import CORE_DIRECTORY, read_folder

    definitions, _ = read_folder(CORE_DIRECTORY)
    return {name: data["procedure"] for name, data in definitions.items() if data.get("paid") is False}


def confirmed_by(client: Any, row: Mapping[str, Any]) -> str | None:
    """Who confirms that this automation's work is free (``engine`` or ``admin``), or None. An approval that cannot be read confirms nothing."""
    definition = definition_of(row) or {}
    procedure = _free_engine_procedures().get(str(definition.get("id")))
    if procedure is not None and procedure == row.get("procedureKey") == definition.get("procedure", procedure):
        return ENGINE
    try:
        stored = (client.get_record_with_fields(MODEL, row["id"], APPROVAL_FIELD) or {}).get(APPROVAL_FIELD)
    except Exception:
        return None   # a site whose API has no such field yet, or cannot be asked
    return ADMIN if stored == approval_of(row) else None


def counted_as_paid(client: Any) -> list[dict[str, Any]]:
    """The site's automations whose definition says free and that count as paid because nothing confirms it, each with what an admin needs to judge it."""
    from ..graphql_authoring import AUTOMATION_FIELDS

    found = []
    for row in sorted(client.list_tenant_rows(MODEL, AUTOMATION_FIELDS), key=lambda item: str(item["id"])):
        if says_free(row) and confirmed_by(client, row) is None:
            found.append({"automationId": row["id"], "procedureKey": row.get("procedureKey"), "definitionId": row.get("definitionId"), "enabled": row.get("enabled"),
                          "responsibility": row.get("responsibility"), "updatedAt": row.get("updatedAt")})
    return found


def approve(client: Any, automation_id: str, *, apply: bool) -> dict[str, Any]:
    """Approve an automation's work as free, as it stands now. The site's API refuses the write from anyone but an admin."""
    row = client.get_record(MODEL, automation_id)
    if not row:
        raise ValueError(f"automation {automation_id} does not exist.")
    if not says_free(row):
        raise ValueError(f"automation {automation_id} has no registered definition that says its work is free, so there is nothing to approve.")
    if confirmed_by(client, row):
        return {"automationId": automation_id, "status": "unchanged", "applied": False}
    if apply:
        client.update_record(MODEL, {"id": automation_id, APPROVAL_FIELD: approval_of(row)})
    return {"automationId": automation_id, "status": "approved", "applied": apply}


def approve_definition(client: Any, automation_id: str, *, procedure: str, definition: Mapping[str, Any]) -> str:
    """The deploy's approval of a definition in Git, for the automation it lands on. Returns ``unchanged`` or ``approved``."""
    reviewed = {"id": automation_id, "procedureKey": procedure, "definition": dict(definition)}
    if confirmed_by(client, reviewed):
        return "unchanged"
    client.update_record(MODEL, {"id": automation_id, APPROVAL_FIELD: approval_of(reviewed)})
    return "approved"


def _client_for(site: str | None, lane: str | None) -> Any:
    """The client every operator command uses, for the site and lane named here or the ones ``papyrus`` itself would choose."""
    from .. import site_selection
    from ..agent_definitions.cli import _client
    from ..user_auth_mode import LANE_VARIABLE

    if site:
        os.environ[site_selection.SITE_VARIABLE] = site
    if lane:
        os.environ[LANE_VARIABLE] = lane
    site_selection.install()
    return _client()


def _read_policy(client: Any) -> Any:
    from ..agent_definitions.cli import _policy_store_for_site

    return _policy_store_for_site(client).read(client.tenant_id)


def main(argv: list[str], *, client: Any = None, out: Any = None, read_policy: Any = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m papyrus_content.agent_policy.free_work", description="Agents whose definition says their work is free.")
    parser.add_argument("--site", help="one of your signed-in sites, such as newsroom.example.com")
    parser.add_argument("--auth", choices=("user", "iam"), help="the lane: your sign-in (the default) or the operator's AWS role")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="the automations that count as paid until an admin approves them")
    reporting = commands.add_parser("report", help="which automations would count as paid, and whether a normal week fits in the site's budget (reads only)")
    reporting.add_argument("--json", action="store_true")
    approving = commands.add_parser("approve", help="approve one automation's work as free (admins)")
    approving.add_argument("automation_id")
    approving.add_argument("--apply", action="store_true")
    options = parser.parse_args(argv)
    try:
        client = client or _client_for(options.site, options.auth)
        if options.command == "report":
            from .usage_impact import write_report

            write_report(client, read_policy or _read_policy, out or sys.stdout, as_json=options.json)
            return 0
        result = {"countedAsPaid": counted_as_paid(client)} if options.command == "list" else approve(client, options.automation_id, apply=options.apply)
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, default=str), file=out or sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
