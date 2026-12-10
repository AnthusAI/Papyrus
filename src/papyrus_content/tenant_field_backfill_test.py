"""``content backfill-tenant-id`` (PPY-8f9462): the plan, the writes, and which models it can reach. The rules are in automation-tenant-id.feature."""
from __future__ import annotations

import pytest

from papyrus_content.graphql_authoring import LIST_DEFINITIONS, MUTATIONS
from papyrus_content.tenancy import TENANT_FIELD_MODELS
from papyrus_content.tenant_field_backfill import (
    COMPOSITE_SORT_KEY_PARTNERS, UPDATED_AT_IN_UPDATE_INPUT, apply_tenant_id_backfill, kept_fields, plan_model, plan_tenant_id_backfill, reachable_models, unreachable_models)


class Owners:
    """Rows by model; ``list_row_owners`` and ``update_record_unscoped`` as the authoring client offers them."""

    def __init__(self, rows):
        self.rows, self.writes = rows, []

    def list_row_owners(self, model, extra_fields=()):
        return [dict(row) for row in self.rows.get(model, [])]

    def update_record_unscoped(self, model, payload):
        self.writes.append((model, payload))


def test_every_model_is_reached_or_named_as_not_reached():
    assert set(reachable_models()) | set(unreachable_models()) == TENANT_FIELD_MODELS
    assert all(model in LIST_DEFINITIONS and model in MUTATIONS for model in reachable_models())
    assert "Automation" in reachable_models()


def test_a_row_is_stamped_left_or_listed_by_its_owner():
    plan = plan_model("Automation", "alpha", [{"id": "b"}, {"id": "a", "tenantId": None}, {"id": "c", "tenantId": "alpha"}, {"id": "d", "tenantId": "beta"}])
    assert (plan.stamp, plan.already, plan.other_tenant) == (["a", "b"], 1, ["d"])
    assert plan.counts() == {"rows": 4, "stamp": 2, "alreadyStamped": 1, "otherTenant": 1}


def test_apply_writes_the_tenant_and_sends_the_rows_own_timestamp_back():
    client = Owners({"Automation": [{"id": "rate", "updatedAt": "2026-11-01T00:00:00Z"}, {"id": "mine", "tenantId": "alpha"}],
                     "Message": [{"id": "m1"}],
                     "Assignment": [{"id": "a1", "status": "open", "updatedAt": "2026-10-21T01:10:55Z"}]})
    plan = plan_tenant_id_backfill(client, "alpha")
    assert client.writes == []   # planning writes nothing
    assert plan.pending_writes == 3
    assert apply_tenant_id_backfill(client, plan) == {"Assignment": 1, "Automation": 1, "Message": 1}
    assert sorted(client.writes, key=lambda write: write[0]) == [
        ("Assignment", {"id": "a1", "status": "open", "updatedAt": "2026-10-21T01:10:55Z", "tenantId": "alpha"}),
        ("Automation", {"id": "rate", "updatedAt": "2026-11-01T00:00:00Z", "tenantId": "alpha"}),
        ("Message", {"id": "m1", "tenantId": "alpha"})]   # a row with no timestamp sends none
    implicit = Owners({"ProcedureRun": [{"id": "r1", "updatedAt": "2026-11-01T00:00:00Z"}]})
    plan = plan_tenant_id_backfill(implicit, "alpha", ["ProcedureRun"])
    apply_tenant_id_backfill(implicit, plan)
    assert implicit.writes == [("ProcedureRun", {"id": "r1", "tenantId": "alpha"})]   # its update input has no updatedAt: the API would refuse it
    assert plan.to_dict()["timestampNotKept"] == ["ProcedureRun"]


def test_a_model_the_command_cannot_reach_is_refused_by_name():
    with pytest.raises(ValueError, match="ReaderVote"):
        plan_tenant_id_backfill(Owners({}), "alpha", ["ReaderVote"])


def test_the_tenant_id_is_validated():
    with pytest.raises(Exception, match="Tenant id"):
        plan_tenant_id_backfill(Owners({}), "Not A Tenant")


def schema_models():
    """(model name, model body) for every model of every data schema in the repository."""
    import re
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    for path in [root / "amplify" / "data" / "resource.ts", *sorted((root / "amplify").glob("plugins/*/**/*.ts")), *sorted((root / "amplify").glob("functions/**/resource.ts"))]:
        text = path.read_text()
        for model in re.finditer(r"^\s{2,4}([A-Z][A-Za-z]+): a\s*\n?\s*\.model\(", text, re.M):
            body = text[model.end():]
            nxt = re.search(r"^\s{2,4}[A-Z][A-Za-z]+: a\s*\n?\s*\.(model|customType|enum)\(", body, re.M)
            yield model.group(1), body[:nxt.start()] if nxt else body


def test_the_models_whose_update_input_accepts_updated_at_are_the_ones_that_declare_it():
    import re
    from papyrus_content.tenant_adoption import ADOPTION_MODEL_ORDER

    written = set(reachable_models()) | set(ADOPTION_MODEL_ORDER)
    declared = {name for name, body in schema_models() if name in written and re.search(r"^\s+updatedAt: a\.", body, re.M)}
    assert UPDATED_AT_IN_UPDATE_INPUT == declared
    assert set(COMPOSITE_SORT_KEY_PARTNERS) <= UPDATED_AT_IN_UPDATE_INPUT


def composite_sort_keys_with_updated_at() -> dict[str, tuple[str, ...]]:
    """Every model's composite index sort key fields that hold updatedAt, besides updatedAt, read from every data schema in the repository."""
    import re
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    found: dict[str, set[str]] = {}
    for path in [root / "amplify" / "data" / "resource.ts", *sorted((root / "amplify").glob("plugins/*/**/*.ts")), *sorted((root / "amplify").glob("functions/**/resource.ts"))]:
        text = path.read_text()
        for model in re.finditer(r"^\s{2,4}([A-Z][A-Za-z]+): a\s*\n?\s*\.model\(", text, re.M):
            body = text[model.end():]
            nxt = re.search(r"^\s{2,4}[A-Z][A-Za-z]+: a\s*\n?\s*\.(model|customType|enum)\(", body, re.M)
            body = body[:nxt.start()] if nxt else body
            for keys in re.findall(r"\.sortKeys\(\[([^\]]+)\]\)", body):
                names = [name.strip().strip('"') for name in keys.split(",")]
                if len(names) > 1 and "updatedAt" in names:
                    found.setdefault(model.group(1), set()).update(name for name in names if name != "updatedAt")
    return {model: tuple(sorted(names)) for model, names in found.items()}


def test_every_composite_sort_key_holding_updated_at_is_in_the_map():
    declared = composite_sort_keys_with_updated_at()
    assert declared, "the schema reader found no composite key; it is reading the wrong files"
    reached = {model: names for model, names in declared.items() if model in reachable_models()}
    assert {model: tuple(sorted(names)) for model, names in COMPOSITE_SORT_KEY_PARTNERS.items()} == reached


def test_every_stamp_keeps_the_timestamp_and_its_key_partners():
    assert kept_fields("Message") == ("updatedAt",)
    assert kept_fields("ProcedureRun") == ()
    assert kept_fields("Assignment") == ("updatedAt", "status")
