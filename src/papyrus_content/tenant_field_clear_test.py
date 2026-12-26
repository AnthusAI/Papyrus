import pytest

from papyrus_content.tenant_field_clear import apply_tenant_id_clear, plan_tenant_id_clear


class SiteWithRows:
    def __init__(self, rows):
        self.rows = rows
        self.writes = []

    def list_row_owners(self, model_name, extra_fields=()):
        return [dict(row) for row in self.rows]

    def update_record_unscoped(self, model_name, payload):
        self.writes.append((model_name, payload))


ROWS = [
    {"id": "hygiene", "tenantId": "anth-us", "updatedAt": "2026-12-25T16:00:00Z"},
    {"id": "rate", "tenantId": None, "updatedAt": "2026-12-01T00:00:00Z"},
]


def test_the_dry_run_names_the_rows_it_would_clear_and_writes_nothing():
    site = SiteWithRows(ROWS)
    plan = plan_tenant_id_clear(site, "Automation", ["hygiene", "rate", "missing"])
    assert plan.clear == ["hygiene"] and plan.already_without == ["rate"] and plan.not_found == ["missing"]
    assert site.writes == []


def test_applying_sends_only_the_cleared_tenant_with_the_rows_own_updated_time():
    site = SiteWithRows(ROWS)
    assert apply_tenant_id_clear(site, plan_tenant_id_clear(site, "Automation", ["hygiene", "rate"])) == 1
    assert site.writes == [("Automation", {"id": "hygiene", "updatedAt": "2026-12-25T16:00:00Z", "tenantId": None})]


def test_it_never_clears_a_whole_table():
    with pytest.raises(ValueError, match="needs --ids"):
        plan_tenant_id_clear(SiteWithRows(ROWS), "Automation", [])


def test_a_model_the_command_does_not_cover_is_refused():
    with pytest.raises(ValueError, match="cannot be cleared"):
        plan_tenant_id_clear(SiteWithRows(ROWS), "Item", ["x"])
