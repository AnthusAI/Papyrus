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
