"""Whether an agent's work is paid: what its definition states, and who confirms that it is free (free_work.py)."""
from __future__ import annotations

import io
import json
from types import SimpleNamespace

import pytest

from papyrus_content.agent_definitions import release
from papyrus_content.agent_definitions.definition import Definition, core_definition
from papyrus_content.agent_policy import PolicyGate, free_work
from papyrus_content.agent_policy.resolve import PolicyState
from papyrus_content.graphql_authoring import AUTOMATION_FIELDS

DOCUMENT = {"schemaVersion": 1, "site": {}, "agents": {"digest": {"rung": "propose"}, "hygiene": {"rung": "propose"}}}


class Site:
    """One site's automations. ``admin`` False is a person outside the admin group: the API refuses the approval field to them, as the data schema says."""

    def __init__(self, *rows, admin=True, knows_the_field=True):
        self.rows, self.admin, self.knows_the_field = {row["id"]: row for row in rows}, admin, knows_the_field

    def get_record(self, model, record_id):
        row = self.rows.get(record_id)
        return None if row is None else {name: value for name, value in row.items() if name != free_work.APPROVAL_FIELD}

    def get_record_with_fields(self, model, record_id, fields):
        if not self.knows_the_field:
            raise RuntimeError(f"FieldUndefined: Field '{fields}' in type 'Automation' is undefined")
        return self.rows.get(record_id)

    def list_tenant_rows(self, model, fields):
        return [self.get_record(model, record_id) for record_id in self.rows]

    def update_record(self, model, payload):
        if free_work.APPROVAL_FIELD in payload and not self.admin:
            raise RuntimeError("Not Authorized to access updateAutomation on type Mutation")
        self.rows[payload["id"]].update(payload)


def automation(name="digest", *, paid=False, procedure="site.digest", definition=None, **fields):
    return {"id": name, "enabled": True, "responsibility": name, "procedureKey": procedure, "definitionId": name,
            "definition": json.dumps(definition or {"id": name, "procedure": procedure, "paid": paid}), **fields}


def paid_as_the_runner_sees_it(site, name="digest", procedure=None):
    gate = PolicyGate(site, policy=SimpleNamespace(read=lambda tenant: PolicyState(1, DOCUMENT)), tenant_id="alpha")
    decision = gate.decide({"trigger": {"automationId": name}, "procedureKey": procedure or site.rows[name]["procedureKey"]})
    assert decision.start, decision
    return decision.paid


def test_a_paid_flag_follows_the_budget_rules():
    site = Site(automation())
    assert paid_as_the_runner_sees_it(site) is None, "free work nobody confirmed counts as paid"
    free_work.approve(site, "digest", apply=True)
    assert paid_as_the_runner_sees_it(site) is False
    assert paid_as_the_runner_sees_it(site, procedure="site.other") is None, "the approval is of the automation's own procedure"
    assert paid_as_the_runner_sees_it(Site(automation(paid=True))) is True


def test_an_admins_approval_keeps_working_while_the_agent_stands_as_approved():
    site = Site(automation())
    free_work.approve(site, "digest", apply=True)
    site.rows["digest"].update(title="Another title", enabled=True, inputTemplate="{}", updatedBy="someone")
    assert paid_as_the_runner_sees_it(site) is False and free_work.counted_as_paid(site) == []
    for change in ({"procedureKey": "site.other"}, {"definition": json.dumps({"id": "digest", "procedure": "site.digest", "paid": False, "tier": "editorial"})}):
        changed = Site({**site.rows["digest"], **change})
        assert paid_as_the_runner_sees_it(changed) is None and [row["automationId"] for row in free_work.counted_as_paid(changed)] == ["digest"]


def test_the_approval_is_refused_to_a_person_who_is_not_an_admin():
    site = Site(automation(), admin=False)
    with pytest.raises(RuntimeError, match="Not Authorized"):
        free_work.approve(site, "digest", apply=True)
    assert paid_as_the_runner_sees_it(site) is None


def test_the_engines_own_free_agents_need_no_approval():
    shipped = core_definition("hygiene")
    row = automation("hygiene", procedure=shipped["procedure"], definition=shipped)
    assert paid_as_the_runner_sees_it(Site(row), "hygiene") is False
    assert paid_as_the_runner_sees_it(Site({**row, "procedureKey": "site.other"}), "hygiene") is None


def test_a_site_whose_api_has_no_approval_field_yet_counts_the_work_as_paid():
    assert paid_as_the_runner_sees_it(Site(automation(**{free_work.APPROVAL_FIELD: "anything"}), knows_the_field=False)) is None
    assert free_work.APPROVAL_FIELD not in AUTOMATION_FIELDS, "the shared runner reads sites that do not have the field yet, so no common read selects it"


def test_the_list_names_only_free_agents_that_nothing_confirms():
    approved = automation("approved")
    approved[free_work.APPROVAL_FIELD] = free_work.approval_of(approved)
    shipped = core_definition("hygiene")
    site = Site(automation("unconfirmed"), approved, automation("paid-agent", paid=True), automation("hygiene", procedure=shipped["procedure"], definition=shipped),
                {"id": "no-definition", "procedureKey": "p"})
    out = io.StringIO()
    assert free_work.main(["list"], client=site, out=out) == 0
    assert [(row["automationId"], row["procedureKey"]) for row in json.loads(out.getvalue())["countedAsPaid"]] == [("unconfirmed", "site.digest")]
    assert free_work.main(["approve", "unconfirmed"], client=site, out=io.StringIO()) == 0 and len(free_work.counted_as_paid(site)) == 1, "a dry run approves nothing"
    assert free_work.main(["approve", "unconfirmed", "--apply"], client=site, out=io.StringIO()) == 0 and free_work.counted_as_paid(site) == []
    assert free_work.main(["approve", "paid-agent", "--apply"], client=site, out=io.StringIO()) == 2


def test_the_deploy_approves_what_git_holds_and_not_what_the_record_holds():
    in_git = Definition("digest", {"id": "digest", "procedure": "site.digest", "paid": False}, "site")
    for row, expected in ((automation(), False), (automation(procedure="site.other"), None)):
        site = Site(row)
        assert release._approve_free_work(site, "digest", in_git) == "approved"
        assert paid_as_the_runner_sees_it(site) is expected
    assert release._approve_free_work(site, "digest", in_git) == "unchanged"
    assert release._approve_free_work(Site(automation(), admin=False), "digest", in_git) == "not approved"
    assert release._approve_free_work(site, "digest", Definition("digest", {**in_git.data, "paid": True}, "site")) is None
