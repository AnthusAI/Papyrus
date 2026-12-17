import pytest

from ..operator_errors import GraphQLRequestError, GraphQLTimeoutError
from .lines import _working_issues


def test_only_explicit_current_same_site_working_issue_links_are_offered(monkeypatch):
    monkeypatch.setattr("papyrus_content.tenancy.is_shared_stack", lambda: True)
    class Site:
        tenant_id = "site"

        def index_many(self, index, lineages, *, fields):
            assert fields == "lineageId tenantId"
            assert index == "itemsByLineageAndVersion"
            assert lineages == ["real", "stale", "wrong-result", "foreign"]
            return {"real": [{"lineageId": "real", "tenantId": "site"}],
                    "wrong-result": [{"lineageId": "unrelated", "tenantId": "site"}],
                    "foreign": [{"lineageId": "foreign", "tenantId": "other-site"}]}

    def delivery(id, working=None, channel="email"):
        versions = [{"number": 1, "workingStory": working}] if working else []
        return {"id": id, "channel": channel, "version": 1, "versions": versions}

    old_link = {**delivery("old-link", "unused"), "version": 2, "versions": [
        {"number": 1, "workingStory": "unused"}, {"number": 2}]}
    assert _working_issues(Site(), [delivery("backed", "real"), delivery("legacy"), delivery("missing", "stale"),
                                   delivery("wrong", "wrong-result"), delivery("foreign", "foreign"), delivery("x", "real", "x"),
                                   old_link]) == {"backed": "real"}


def test_normal_delivery_list_makes_no_story_lookup():
    assert _working_issues(object(), [{"id": "legacy", "channel": "email", "version": 1}]) == {}

@pytest.mark.parametrize("error", [GraphQLTimeoutError("timeout"), GraphQLRequestError("unauthorized", status_code=403)])
def test_unavailable_issue_lookup_omits_story_links_without_failing_the_delivery_list(error, caplog):
    class Site:
        def index_many(self, index, lineages, *, fields):
            raise error

    assert _working_issues(Site(), [
        {"id": "backed", "channel": "email", "version": 1, "versions": [{"number": 1, "workingStory": "private"}]},
        {"id": "legacy", "channel": "email", "version": 1},
    ]) == {}
    assert "keeping Delivery links only" in caplog.text
    assert "private" not in caplog.text
