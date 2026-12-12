"""``content backfill-tenant-id`` (PPY-8f9462): the plan, the writes, and which models it can reach. The rules are in automation-tenant-id.feature."""
from __future__ import annotations

import pytest

from papyrus_content.graphql_authoring import LIST_DEFINITIONS, MUTATIONS
from papyrus_content.tenancy import TENANT_FIELD_MODELS
from papyrus_content.tenant_field_backfill import (
    COMPOSITE_SORT_KEYS, apply_tenant_id_backfill, composite_closure, kept_fields, plan_model, plan_tenant_id_backfill, reachable_models, unreachable_models)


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
    assert plan.counts() == {"rows": 4, "stamp": 2, "alreadyStamped": 1, "otherTenant": 1, "unwritable": 0}


def test_apply_writes_the_tenant_and_sends_the_rows_own_timestamp_back():
    client = Owners({"Automation": [{"id": "rate", "updatedAt": "2026-11-01T00:00:00Z"}, {"id": "mine", "tenantId": "alpha"}],
                     "Message": [{"id": "m1"}],
                     "Assignment": [{"id": "a1", "status": "open", "updatedAt": "2026-10-21T01:10:55Z", "createdAt": "2026-10-21T01:10:55Z",
                                     "priority": 70}]})
    plan = plan_tenant_id_backfill(client, "alpha")
    assert client.writes == []   # planning writes nothing
    assert plan.pending_writes == 3
    assert apply_tenant_id_backfill(client, plan) == {"Assignment": 1, "Automation": 1, "Message": 1}
    assert sorted(client.writes, key=lambda write: write[0]) == [
        ("Assignment", {"id": "a1", "status": "open", "updatedAt": "2026-10-21T01:10:55Z", "createdAt": "2026-10-21T01:10:55Z", "priority": 70,
                        "tenantId": "alpha"}),
        ("Automation", {"id": "rate", "updatedAt": "2026-11-01T00:00:00Z", "tenantId": "alpha"}),
        ("Message", {"id": "m1", "tenantId": "alpha"})]   # a row with no timestamp sends none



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
    for path in [root / "amplify" / "data" / "resource.ts", *sorted((root / "amplify").glob("plugins/*/**/*.ts")),
                 *sorted((root / "amplify").glob("functions/**/resource.ts")), *sorted((root / "amplify").glob("functions/**/schema.ts"))]:
        text = path.read_text()
        for model in re.finditer(r"^\s{2,6}([A-Z][A-Za-z]+): a\s*\n?\s*\.model\(", text, re.M):
            body = text[model.end():]
            nxt = re.search(r"^\s{2,6}[A-Z][A-Za-z]+: a\s*\n?\s*\.(model|customType|enum)\(", body, re.M)
            yield model.group(1), body[:nxt.start()] if nxt else body


def test_every_model_the_stamp_or_the_adoption_writes_declares_updated_at():
    """Only a declared updatedAt is in a model's update input; on a model that leaves it implicit the API refuses the field and the resolver gives
    every write the time of the write, so a stamp could not keep it (PPY-b1edf1)."""
    import re
    from papyrus_content.tenant_adoption import ADOPTION_MODEL_ORDER

    written = set(reachable_models()) | set(ADOPTION_MODEL_ORDER)
    declared = {name for name, body in schema_models() if re.search(r"^\s+updatedAt: a\.", body, re.M)}
    assert sorted(written - declared) == []


def composite_sort_keys() -> dict[str, tuple[tuple[str, ...], ...]]:
    """Every model's composite index sort keys (two fields or more), read from every data schema in the repository."""
    import re

    found: dict[str, set[tuple[str, ...]]] = {}
    for name, body in schema_models():
        for keys in re.findall(r"\.sortKeys\(\[([^\]]+)\]\)", body):
            names = tuple(key.strip().strip('"') for key in keys.split(","))
            if len(names) > 1:
                found.setdefault(name, set()).add(names)
    return {model: tuple(sorted(keys)) for model, keys in found.items()}


def composite_sort_keys_with_updated_at() -> dict[str, tuple[str, ...]]:
    """Every model's composite index sort key fields that hold updatedAt, besides updatedAt."""
    return {model: tuple(sorted({name for key in keys if "updatedAt" in key for name in key if name != "updatedAt"}))
            for model, keys in composite_sort_keys().items() if any("updatedAt" in key for key in keys)}


def test_every_composite_sort_key_of_a_reached_model_is_in_the_map():
    declared = composite_sort_keys()
    assert declared, "the schema reader found no composite key; it is reading the wrong files"
    reached = {model: keys for model, keys in declared.items() if model in reachable_models()}
    assert {model: tuple(sorted(keys)) for model, keys in COMPOSITE_SORT_KEYS.items()} == reached


def test_every_stamp_keeps_the_timestamp_and_every_partner_its_writes_pull_in():
    assert kept_fields("Message") == ("updatedAt",)   # responseStatus#createdAt shares nothing with what the stamp names
    assert kept_fields("ProcedureRun") == ("updatedAt",)
    # status#updatedAt -> status; status#createdAt -> createdAt; priority#createdAt -> priority (the second failure on 6.7.2)
    assert kept_fields("Assignment") == ("updatedAt", "createdAt", "priority", "status")


def test_a_stamp_satisfies_every_composite_key_it_touches():
    for model, keys in COMPOSITE_SORT_KEYS.items():
        named = {"updatedAt", "tenantId", *kept_fields(model)}
        for key in keys:
            assert not (named & set(key)) or set(key) <= named, (model, key)


def test_the_closure_follows_keys_through_shared_fields():
    assert composite_closure("ModelAttachment", {"role"}) == ("ownerKind", "sortKey")
    assert composite_closure("ModelAttachment", {"tenantId"}) == ()


def test_a_row_with_an_empty_partner_is_listed_and_never_written():
    plan = plan_model("Assignment", "alpha", [
        {"id": "full", "status": "open", "updatedAt": "u", "createdAt": "c", "priority": 5},
        {"id": "no-priority", "status": "open", "updatedAt": "u", "createdAt": "c"}])
    assert plan.stamp == ["full"] and plan.unwritable == {"no-priority": ["priority"]}
    assert plan.counts()["unwritable"] == 1 and plan.counts()["rows"] == 2


def test_the_adoption_writes_no_model_with_a_composite_sort_key():
    """adopt-tenant-data sends only updatedAt and its own key fields; a composite sort key on one of its models would need the same closure."""
    from papyrus_content.tenant_adoption import ADOPTION_MODEL_ORDER

    assert sorted(set(ADOPTION_MODEL_ORDER) & set(composite_sort_keys())) == []
