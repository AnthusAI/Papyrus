from papyrus_content import agent_catch_up as catching_up
from papyrus_content import item_change_feed as feed

SITE = feed.Site(publication_id="site", appsync_endpoint="https://example.test/graphql", tenant_id="tenant-1")
STORY = {"id": "story-1-v3", "lineageId": "story-1", "stage": "reporting", "type": "ruling", "section": "rulings", "updatedAt": "2026-12-21T20:50:00Z"}
FACT_CHECK_DONE_BY_AGENT = {"itemId": "step-fc-v2", "storyLineageId": "story-1", "stepKey": "fact_check", "state": "done", "actorKind": "agent",
                            "actorLabel": "Ruling fact-checker", "changedAt": "2026-12-21T20:45:00Z"}
INDEX = {"changes": {
    "Item/step_changed": [{"agent": "copy-edit", "responsibility": "improve", "procedure": "story.copy_edit", "filter": {"step": "fact_check", "state": "done", "actorKind": "agent"}},
                          {"agent": "other", "responsibility": "x", "procedure": "p", "filter": {"step": "outline", "state": "done"}}],
    "Item/stage_entered": [{"agent": "copy-edit", "responsibility": "improve", "procedure": "story.copy_edit", "filter": {"stage": "review"}}]}}


class SiteClient:
    def __init__(self, enabled=True, runs=()):
        self.automation = None if enabled is None else {"id": "copy-edit", "enabled": enabled}
        self.runs = list(runs)

    def get_record(self, model, record_id):
        return self.automation

    def list_by_index(self, index, key, **options):
        return self.runs


def test_a_step_the_agent_listens_for_becomes_the_wake_the_feed_would_have_sent():
    requests = catching_up.requests_for("copy-edit", STORY, [FACT_CHECK_DONE_BY_AGENT], INDEX, SITE)
    assert len(requests) == 1
    assert requests[0]["wakeKey"].endswith("|story-1|step-fc-v2|step_changed")


def test_a_stage_the_filter_does_not_name_wakes_nobody():
    assert catching_up.requests_for("copy-edit", STORY, [], INDEX, SITE) == []


def test_a_dry_run_sends_nothing_and_a_send_sends_each_wake_once():
    sent = []
    dry = catching_up.catch_up(client=SiteClient(), story=STORY, steps=[FACT_CHECK_DONE_BY_AGENT], agent="copy-edit", index=INDEX, site=SITE, send=None)
    assert dry["wakes"][0]["sent"] is False and sent == []
    done = catching_up.catch_up(client=SiteClient(), story=STORY, steps=[FACT_CHECK_DONE_BY_AGENT], agent="copy-edit", index=INDEX, site=SITE, send=sent.append)
    assert done["wakes"][0]["sent"] is True and len(sent) == 1


def test_a_wake_the_agent_already_ran_for_is_not_sent_again():
    key = catching_up.requests_for("copy-edit", STORY, [FACT_CHECK_DONE_BY_AGENT], INDEX, SITE)[0]["wakeKey"]
    sent = []
    ran = [{"id": "run-1", "requestedAt": "2026-12-22T00:00:00Z", "wake": {"wakeKey": key}}]
    answer = catching_up.catch_up(client=SiteClient(runs=ran), story=STORY, steps=[FACT_CHECK_DONE_BY_AGENT], agent="copy-edit", index=INDEX, site=SITE, send=sent.append)
    assert answer["wakes"][0]["alreadyRan"] is True and sent == []


def test_a_switched_off_agent_is_refused_and_nothing_is_sent():
    sent = []
    try:
        catching_up.catch_up(client=SiteClient(enabled=False), story=STORY, steps=[FACT_CHECK_DONE_BY_AGENT], agent="copy-edit", index=INDEX, site=SITE, send=sent.append)
    except catching_up.CatchUpError as error:
        assert error.code == "constraint_conflict"
    else:
        raise AssertionError("a switched-off agent must be refused")
    assert sent == []


class RouterReader:
    def __init__(self, tenant="tenant-1"):
        self.publication = {"publicationId": "site", "appsyncEndpoint": "https://example.test/graphql", "tenantId": tenant, "siteBucket": "bucket", "openaiKeyParameter": "/key"}

    def router_config(self, monitor):
        return {"publications": [self.publication]}


class CommandClient(SiteClient):
    endpoint = "https://example.test/graphql"

    def list_by_index(self, index, key, **options):
        if index == "itemsByLineageAndVersion" and key == "story-1":
            return [{**STORY, "versionNumber": 3, "versionState": "current"}]
        return self.runs


def test_the_command_takes_the_tenant_from_the_router_publication_and_a_public_id(monkeypatch):
    import io
    import json

    from papyrus_content import story_reference

    tenants, asked = [], []
    monkeypatch.setattr(story_reference, "resolve_story_reference", lambda client, reference: asked.append(reference.public_id) or story_reference.ResolvedStory("story-1", reference.public_id, reference.given, reference.kind))
    monkeypatch.setattr("papyrus_content.story_checklist.read_steps", lambda client, lineage: [FACT_CHECK_DONE_BY_AGENT])

    class Store:
        def current_version(self, tenant, kind):
            return 1

        def read_current(self, tenant, kind):
            return INDEX

    out = io.StringIO()
    code = catching_up.catch_up_command(["--agent", "copy-edit", "--subject", "5c62aece", "--monitor", "m", "--publication", "site"], out,
                                        client_factory=lambda tenant: tenants.append(tenant) or CommandClient(), reader_factory=lambda: RouterReader(),
                                        site_store_factory=lambda client: Store(), timers_factory=lambda publication: type("NoTimers", (), {"pending_due_at": staticmethod(lambda kind, subject: None)})())
    answer = json.loads(out.getvalue())
    assert code == 0 and tenants == ["tenant-1"] and asked == ["5c62aece"]
    assert answer["result"]["wakes"][0]["sent"] is False


def test_an_index_with_no_listener_of_the_agent_says_so():
    answer = catching_up.catch_up(client=SiteClient(), story=STORY, steps=[FACT_CHECK_DONE_BY_AGENT], agent="copy-edit", index={"changes": {}}, site=SITE, send=None)
    assert "holds no listener of copy-edit" in answer["note"] and "write-listeners --dry-run" in answer["note"]


def test_an_index_with_listeners_the_story_does_not_stand_in_says_what_both_are():
    answer = catching_up.catch_up(client=SiteClient(), story=STORY, steps=[{**FACT_CHECK_DONE_BY_AGENT, "state": "open"}], agent="copy-edit", index=INDEX, site=SITE, send=None)
    assert "The index holds these listeners of copy-edit" in answer["note"] and '"state": "open"' in answer["note"]


PAID_INDEX = {"changes": {"Item/step_changed": [{"agent": "finish", "responsibility": "finish", "procedure": "ruling_finish", "paid": True, "serialBy": "subject",
                                                 "filter": {"step": "fact_check", "state": "done"}}]}}


def test_a_paid_agent_with_a_pending_quiet_window_is_not_sent_a_second_start_and_the_dry_run_says_when_it_fires():
    sent = []
    client = SiteClient()
    client.automation = {"id": "finish", "enabled": True}
    asked = []

    def pending_timer(kind, subject):
        asked.append((kind, subject))
        return "2026-12-25T15:36:00Z"

    answer = catching_up.catch_up(client=client, story=STORY, steps=[FACT_CHECK_DONE_BY_AGENT], agent="finish", index=PAID_INDEX, site=SITE, send=sent.append, pending_timer=pending_timer)
    wake = answer["wakes"][0]
    assert sent == [] and wake["sent"] is False and wake["waitingForQuietWindowUntil"] == "2026-12-25T15:36:00Z"
    assert asked == [("quiet:finish", "story-1")]


def test_a_paid_agent_with_no_pending_quiet_window_is_sent_its_wake():
    sent = []
    client = SiteClient()
    client.automation = {"id": "finish", "enabled": True}
    answer = catching_up.catch_up(client=client, story=STORY, steps=[FACT_CHECK_DONE_BY_AGENT], agent="finish", index=PAID_INDEX, site=SITE, send=sent.append, pending_timer=lambda kind, subject: None)
    assert answer["wakes"][0]["sent"] is True and len(sent) == 1
