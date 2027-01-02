"""CLI entry for ``papyrus content adopt-tenant-data``."""

from __future__ import annotations

import json

from .graphql_authoring import create_authoring_client
from .options import normalize_string, parse_options
from .tenancy import TENANT_ID_ENVIRONMENT_VARIABLE, tenant_id_from_environment, validate_tenant_id
from .tenant_adoption import apply_repair_of_rows_of_tenant_stories, apply_tenant_adoption, plan_repair_of_rows_of_tenant_stories, plan_tenant_adoption


def adoption_tenant_from_options(options: dict) -> str:
    if tenant_id_from_environment():
        raise ValueError(
            f"content adopt-tenant-data reads every row, so {TENANT_ID_ENVIRONMENT_VARIABLE} must not be set; pass --tenant instead."
        )
    tenant_id = normalize_string(options.get("tenant"))
    if not tenant_id:
        raise ValueError("content adopt-tenant-data requires --tenant <id>.")
    return validate_tenant_id(tenant_id)


def content_adopt_tenant_data(flags: list[str]) -> None:
    options = parse_options(flags)
    apply = bool(options.get("apply"))
    tenant_id = adoption_tenant_from_options(options)
    models = [name for name in (normalize_string(options.get("models")) or "").split(",") if name] or None
    client, _claims = create_authoring_client(None, site_tenant=False)
    if options.get("rows-of-tenant-stories"):
        if models:
            raise ValueError("content adopt-tenant-data --rows-of-tenant-stories repairs Items only; leave out --models.")
        report_repair_of_rows_of_tenant_stories(client, tenant_id, apply=apply, as_json=bool(options.get("json")), only_steps=bool(options.get("only-steps")))
        return
    if options.get("only-steps"):
        raise ValueError("content adopt-tenant-data --only-steps goes with --rows-of-tenant-stories.")
    plan = plan_tenant_adoption(client, tenant_id, models)
    payload = plan.to_dict()
    payload["mode"] = "applied" if apply else "dry run"
    if apply:
        payload["written"] = apply_tenant_adoption(client, plan)
    if options.get("json"):
        print(json.dumps(payload, indent=2))
        return
    print(f"content adopt-tenant-data for {tenant_id} ({payload['mode']}): pending writes {payload['pendingWrites']}")
    for model_name, report in payload["models"].items():
        counts = report["counts"]
        print(
            f"  {model_name}: adopt {counts['adopt']}, re-id {counts['reid']}, "
            f"already adopted {counts['alreadyAdopted']}, other tenant (untouched) {counts['otherTenant']}, "
            f"conflicts (untouched) {counts['conflicts']}"
        )
        for label, ids in report["sample"].items():
            if ids:
                print(f"    {label}: {', '.join(ids)}")
    if apply:
        print(f"  written: {payload['written']}")
    else:
        print("  nothing was written; rerun with --apply to perform it.")


def report_repair_of_rows_of_tenant_stories(client, tenant_id: str, *, apply: bool, as_json: bool, only_steps: bool = False) -> None:
    """The repair for a site that also holds Items which rightly carry no tenant: every row it would change is listed, and the rest is only counted."""
    plan = plan_repair_of_rows_of_tenant_stories(client, tenant_id, only_steps=only_steps)
    payload = plan.to_dict()
    payload["mode"] = "applied" if apply else "dry run"
    if apply:
        payload["written"] = apply_repair_of_rows_of_tenant_stories(client, plan)
    if as_json:
        print(json.dumps(payload, indent=2))
        return
    print(f"content adopt-tenant-data --rows-of-tenant-stories for {tenant_id} ({payload['mode']}): pending writes {payload['pendingWrites']}")
    for label, group in (("step given the tenant", payload["stepsGivenTheTenant"]), ("key given the tenant", payload["keysGivenTheTenant"])):
        for change in group:
            fields = "; ".join(f"{name}: {values['was']!r} -> {values['willBe']!r}" for name, values in change["changes"].items())
            print("\t".join([label, change["id"], f"story {change['story']}", fields]))
    print(f"  checklist steps given the tenant because their Story names it: {len(payload['stepsGivenTheTenant'])}")
    if only_steps:
        print("  index keys of the tenant's own rows were not looked at (--only-steps)")
    else:
        print(f"  rows of the tenant whose index keys get the tenant in front: {len(payload['keysGivenTheTenant'])}")
        print(f"  of those, published Stories with no star rating that the rating agent may then judge: {len(payload['storiesTheRatingAgentMayThenJudge'])}")
        for lineage in payload["storiesTheRatingAgentMayThenJudge"]:
            print(f"    {lineage}")
    for reason, count in payload["stepsWithNoTenantLeftAlone"].items():
        print(f"  checklist steps with no tenant left alone because {reason}: {count}")
    for kind, count in payload["otherRowsWithNoTenantByType"].items():
        print(f"  other rows with no tenant, left alone, of type {kind}: {count}")
    if apply:
        print(f"  written: {payload['written']}")
    else:
        print("  nothing was written; rerun with --apply to perform it.")
