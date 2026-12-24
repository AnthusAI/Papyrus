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
