"""The assembler's run over the in-memory records (the behaviour is features_backend/announcements/newsletter-assembler-agent.feature)."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from papyrus_content.announcements import records
from papyrus_content.announcements.assembly import Assembly
from papyrus_content.announcements.decisions import Announcements
from papyrus_content.announcements.deliveries import Deliveries
from papyrus_content.announcements.links import StoryRef
from papyrus_content.announcements import issue_story
from papyrus_content.announcements.fakes import StoryRecordsBackend, story_documents
from papyrus_content.announcements.records_fakes import MemoryDeliveryFiles
from papyrus_content.list_cadence import assembler
from papyrus_content.list_cadence.announce import Candidate
from papyrus_content.list_cadence.settings import validate_document
from papyrus_content.list_cadence.store import ListState

NOW = "2026-11-17T09:00:00Z"   # a Tuesday; the weekly list sends on Monday at 04:00 in New York, which is 09:00 UTC on 2026-11-23
KEY = "roundup:weekly:2026-W48"
ORIGIN = "https://machines.example"


def document(**changes):
    entry = {"name": "Weekly", "cadence": "weekly", "sendAt": {"day": "monday", "time": "04:00"}, "timeZone": "America/New_York",
             "rule": {"sections": [], "types": [], "tags": [], "minStars": 3}, "workingDocument": "delivery", "template": "roundup", "agent": "assembler", "rung": "prepare", **changes}
    return validate_document({"schemaVersion": 1, "lists": {"weekly": entry}})


def story(name, stars=4, at="2026-11-16T10:00:00Z", **fields):
    candidate = Candidate(StoryRef(name, f"{name}-v1", 1), "machines", "article", [], stars)
    return assembler.Qualified(candidate, name.replace("-", " ").title(), f"About {name}.", "", f"{ORIGIN}/{name}", "", at) if not fields else assembler.Qualified(candidate, **fields)


class Site:
    def __init__(self, lists=None, qualified=()):
        backend = StoryRecordsBackend()
        self.backend = backend
        self.deliveries = Deliveries(backend, MemoryDeliveryFiles(backend), documents=story_documents(backend))
        self.announcements = Announcements(backend, self.deliveries)
        self.qualified, self.asked, self.lists = list(qualified), [], lists or document()
        self.services = assembler.Services(state=lambda: ListState(1, self.lists), announcements=self.announcements, qualified=self.ask, stars=lambda lineages: {name: 4 for name in lineages},
                                           account_id="site-one")

    def ask(self, since):
        self.asked.append(since)
        return list(self.qualified)

    def run(self, rung="prepare", now=NOW):
        return assembler.assemble(self.services, policy_rung=lambda list_id: rung, now=now)


def issue(site):
    announcement = site.announcements.by_dedupe_key(KEY)
    (row,) = [row for row in site.deliveries.live_for_announcement(announcement["id"]) if row["channel"] == "email"]
    return row


def test_a_wake_fills_the_coming_issue_with_the_stories_that_qualified_best_first():
    site = Site(qualified=[story("slow-water", 3), story("tide-tables", 5)])
    (done,) = site.run()
    assert done.issue == KEY and done.added == ["tide-tables", "slow-water"] and done.version == 1
    row = issue(site)
    assert row["state"] == "ready" and [slot["story"] for slot in Assembly(site.deliveries).slots(row["id"])] == ["tide-tables", "slow-water"]
    text = site.deliveries.text(row)
    assert text.startswith(f"[Tide Tables]({ORIGIN}/tide-tables) About tide-tables.") and "\n\n" in text


def test_a_second_wake_adds_only_what_is_new_and_leaves_a_pinned_slot_alone():
    site = Site(qualified=[story("tide-tables")])
    site.run()
    row = issue(site)
    Assembly(site.deliveries).rewrite(row["id"], "tide-tables", f"[A person's words]({ORIGIN}/tide-tables) Mine.", replaces=1, by="ada", url=f"{ORIGIN}/tide-tables", now=NOW)
    site.qualified = [story("tide-tables"), story("old-maps")]
    (done,) = site.run()
    assert done.added == ["old-maps"] and done.left_out == {"tide-tables": "already in the issue"}
    assert "A person's words" in site.deliveries.text(issue(site))


def test_nothing_qualified_and_no_issue_makes_nothing():
    site = Site()
    (done,) = site.run()
    assert done.code == "no_items_reached_bar" and site.announcements.by_dedupe_key(KEY) is None and assembler.declaration([done])["run_outcome"] == "nothing"


def test_below_the_rung_draft_it_says_what_it_would_add_and_writes_nothing():
    site = Site(qualified=[story("tide-tables")])
    (done,) = site.run(rung="observe")
    assert done.would_add == ["tide-tables"] and site.announcements.by_dedupe_key(KEY) is None


def test_a_list_whose_issue_is_a_story_gets_the_periods_issue_story_filled_and_its_delivery_rendered_from_it():
    site = Site(lists=document(workingDocument="story", issueType="roundup_issue"), qualified=[story("slow-water", 3), story("tide-tables", 5)])
    (done,) = site.run()
    assert done.added == ["tide-tables", "slow-water"] and done.issue == KEY
    lineage = issue_story.issue_lineage(KEY)
    documents = site.deliveries.documents
    assert [slot["story"] for slot in Assembly(versions=documents).slots(lineage)] == ["tide-tables", "slow-water"]
    row = issue(site)
    assert issue_story.working_story_of(row) == lineage and row["state"] == "ready"
    assert site.deliveries.text(row) == issue_story.render(documents.row(lineage)["_title"], documents.row(lineage)["_body"])
    assert "[Tide Tables]" in site.deliveries.text(row)
    (second,) = site.run()
    assert second.added == [] and len([key for key in site.backend.items if key.startswith(lineage)]) == int(documents.row(lineage)["version"])   # no second issue Story, no new version


def test_a_delivery_list_makes_no_issue_story():
    site = Site(qualified=[story("tide-tables")])
    site.run()
    assert not [row for row in site.backend.items.values() if row.get("type") == "roundup_issue"] and issue_story.working_story_of(issue(site)) is None


def test_an_every_item_list_has_no_issue():
    every = validate_document({"schemaVersion": 1, "lists": {"each": {"name": "Each", "cadence": "each", "rule": {"sections": [], "types": [], "tags": [], "minStars": 3},
                                                                       "workingDocument": "delivery", "template": "alert", "agent": "announce"}}})
    assert Site(lists=every, qualified=[story("a")]).run() == []


def send(site, row, at):
    """The Delivery as it stands after its one attempt closed as sent."""
    site.deliveries._change(row, {"state": "sent", "attempts": json.dumps([{"number": 1, "at": at, "outcome": "sent", "closedAt": at}])}, by="worker", note="sent", now=at)


def test_the_stories_asked_for_are_those_after_the_lists_last_sent_issue():
    site = Site(qualified=[story("tide-tables")])
    site.run()
    sent = issue(site)
    send(site, sent, "2026-11-18T09:00:00Z")
    site.asked.clear()
    site.run(now="2026-11-19T09:00:00Z")
    assert site.asked == [records.utc("2026-11-18T09:00:00Z")]


def test_a_story_rated_under_the_floor_since_leaves_the_issue():
    site = Site(qualified=[story("tide-tables"), story("slow-water")])
    site.run()
    site.qualified = []
    site.services.stars = lambda lineages: {name: 2 if name == "slow-water" else 4 for name in lineages}
    (done,) = site.run()
    assert done.removed == ["slow-water"]


def rows(*specs):
    return [{"id": f"{name}-v1", "lineageId": name, "updatedAt": updated} for name, updated in specs]


def reader(times):
    facts = {name: SimpleNamespace(rated_at=rated, first_published_at=published, title=name.title(), dek="A dek.", body="Words here.\n\nMore.", path=f"/{name}") for name, (rated, published) in times.items()}
    return facts


def test_qualified_stories_reads_newest_first_and_stops_at_a_row_not_updated_since_the_last_issue():
    seen = []
    facts = reader({"new": ("", "2026-11-17T08:00:00Z"), "rated": ("2026-11-17T07:00:00Z", "2026-11-01T00:00:00Z"), "old": ("", "2026-11-10T00:00:00Z"), "never": ("", "")})

    def candidate_of(name):
        seen.append(name)
        return story(name).candidate

    found = list(assembler.qualified_stories(iter(rows(("new", "2026-11-17T08:00:00Z"), ("rated", "2026-11-17T07:00:00Z"), ("old", "2026-11-10T00:00:00Z"), ("never", "2026-11-09T00:00:00Z"))),
                                             "2026-11-12T00:00:00Z", candidate_of=candidate_of, facts_of=facts.__getitem__, origin=ORIGIN + "/"))
    assert [item.lineage for item in found] == ["new", "rated"] and seen == ["new", "rated"]
    assert found[0].url == f"{ORIGIN}/new" and found[0].paragraph == "Words here." and found[0].qualified_at == "2026-11-17T08:00:00Z"


def test_a_run_that_was_not_given_the_sites_addresses_fails_and_never_reads_as_a_day_with_no_stories():
    facts = reader({"new": ("", "2026-11-17T08:00:00Z")})
    facts["new"].path, facts["new"].no_path = "", assembler.NO_SETTINGS
    with pytest.raises(assembler.AssemblerError, match="No Story can be linked"):
        list(assembler.qualified_stories(iter(rows(("new", "2026-11-17T08:00:00Z"))), None, candidate_of=lambda name: story(name).candidate, facts_of=facts.__getitem__, origin=ORIGIN))


def test_a_story_with_no_recorded_time_is_left_out_and_a_translation_is_never_a_new_story():
    facts = reader({"undated": ("", ""), "dated": ("", "2026-11-17T08:00:00Z")})
    translation = Candidate(StoryRef("dated", "dated-v1", 1), None, "article", [], 4, translation=True)
    found = list(assembler.qualified_stories(iter(rows(("undated", "2026-11-17T09:00:00Z"), ("dated", "2026-11-17T08:00:00Z"))), None,
                                             candidate_of=lambda name: translation if name == "dated" else story(name).candidate, facts_of=facts.__getitem__, origin=ORIGIN))
    assert found == []


def run_environment(responsibility, rung="prepare"):
    from papyrus_content.agent_gate.run_context import to_environment
    from papyrus_content.agent_policy.resolve import PolicyState

    return to_environment("run-1", responsibility, PolicyState(1, {"schemaVersion": 1, "agents": {responsibility: {"rung": rung}}}), None)


def test_a_wake_that_is_not_a_story_changing_is_refused():
    with pytest.raises(assembler.AssemblerError, match="woken when a Story enters the published stage"):
        assembler.assemble_issue("a", "v1", "approved", environ=run_environment("newsletter"), services=Site().services)


def test_a_run_that_is_not_the_newsletter_responsibilitys_is_refused():
    with pytest.raises(assembler.AssemblerError, match="adopted as the responsibility"):
        assembler.assemble_issue("a", "v1", "rated", environ=run_environment("announce"), services=Site().services)
    with pytest.raises(assembler.AssemblerError, match="adopted as the responsibility"):
        assembler.assemble_issue("a", "v1", "rated", environ={}, services=Site().services)


def test_the_procedures_answer_names_what_it_did_and_the_version_it_wrote():
    site = Site(qualified=[story("tide-tables")])
    answer = assembler.assemble_issue("tide-tables", "v1", "rated", environ=run_environment("newsletter"), services=site.services, now=NOW)
    assert answer["lists"][0]["added"] == ["tide-tables"] and "run_outcome" not in answer and answer["writes"][0]["operation"] == "announcements_draft"


def test_a_story_published_a_month_ago_and_rated_today_is_new_for_the_next_issue_and_never_offered_again():
    facts = reader({"old-tides": ("2026-11-17T07:00:00Z", "2026-10-10T00:00:00Z")})
    args = dict(candidate_of=lambda name: story(name).candidate, facts_of=facts.__getitem__, origin=ORIGIN)
    first = list(assembler.qualified_stories(iter(rows(("old-tides", "2026-11-17T07:00:00Z"))), "2026-11-16T04:00:00Z", **args))   # the last issue went on the 16th
    later = list(assembler.qualified_stories(iter(rows(("old-tides", "2026-11-17T07:00:00Z"))), "2026-11-23T04:00:00Z", **args))   # the issue that carried it went on the 23rd
    assert [item.lineage for item in first] == ["old-tides"] and later == []


def test_a_list_that_never_sent_starts_one_cadence_period_back_and_not_at_the_whole_archive():
    site = Site(qualified=[story("tide-tables")])
    site.run()
    assert site.asked == [records.utc("2026-11-10T09:00:00Z")]
    daily = Site(lists=document(cadence="daily", sendAt={"time": "07:00"}))
    daily.run()
    assert daily.asked == [records.utc("2026-11-16T09:00:00Z")]


def test_at_the_rung_draft_it_writes_the_draft_issue_and_leaves_its_release_to_a_person():
    site = Site(qualified=[story("tide-tables")])
    (done,) = site.run(rung="draft")
    row = issue(site)
    assert done.added == ["tide-tables"] and row["approval"] == records.HARD and row["state"] == "ready"


# --- an issue that never went, and one that went late ---------------------------------------------------------------------------------------------------

NEXT_KEY = "roundup:weekly:2026-W49"


def _send(site, key, at):
    from papyrus_content.announcements.attempts import Attempts

    row = next(row for row in site.deliveries.for_announcement(records.announcement_id(key)))
    site.deliveries.approve(row, version=int(row["version"]), by="ryan", now=at)
    attempts = Attempts(site.deliveries)
    _, entry = attempts.open(row["id"], by="deliver", now=at)
    return attempts.close(row["id"], entry["number"], "sent", by="deliver", now=at)


def _slots(site, key):
    row = next(row for row in site.deliveries.for_announcement(records.announcement_id(key)))
    return [slot["story"] for slot in Assembly(site.deliveries).slots(row["id"])]


def _with_records(*names):
    site = Site(qualified=[story(name) for name in names])
    for name in names:
        site.backend.add_story(name, stars=4)
    return site


def test_an_unreleased_issue_stays_open_until_the_next_send_time_and_is_then_cancelled():
    site = _with_records("tide-tables")
    site.run()
    (done,) = site.run(now="2026-11-24T09:00:00Z")   # the day after its time: the next issue is open and holds its Stories, and a person may still release the late one
    assert done.issue == NEXT_KEY and not done.cancelled and issue(site)["state"] == "ready"
    (done,) = site.run(now="2026-11-30T09:00:00Z")   # the next issue's time
    assert done.cancelled == [KEY] and site.announcements.by_dedupe_key(KEY)["state"] == "cancelled"
    assert "cancelled roundup:weekly:2026-W48" in assembler.summary_of([done]) and assembler.declaration([done]) == {}
    assert any(KEY in str(entry) for entry in assembler.run_writes([done]))


def test_an_unreleased_issue_a_person_moved_to_a_later_time_is_not_cancelled():
    site = _with_records("tide-tables")
    site.run()
    site.deliveries.move_release(issue(site), "2026-12-02T09:00:00Z", by="ryan", now=NOW)
    (done,) = site.run(now="2026-11-30T09:00:00Z")
    assert not done.cancelled and issue(site)["state"] == "ready"


def test_a_story_a_late_issue_sent_leaves_the_next_one_which_waits_with_no_words():
    site = _with_records("tide-tables")
    site.run()
    site.run(now="2026-11-24T09:00:00Z")
    assert _slots(site, NEXT_KEY) == ["tide-tables"]
    _send(site, KEY, "2026-11-24T10:00:00Z")
    row = next(row for row in site.deliveries.for_announcement(records.announcement_id(NEXT_KEY)))
    assert _slots(site, NEXT_KEY) == [] and row["state"] == "drafted" and site.deliveries.releasable(row, "2026-12-01T09:00:00Z") == (False, "the words are not ready")
    site.qualified.append(story("old-maps"))
    site.backend.add_story("old-maps", stars=4)
    site.services.already_sent = lambda list_id, key, lineages: issue_story.already_sent(site.backend, site.announcements, list_id, key, lineages)
    (done,) = site.run(now="2026-11-25T09:00:00Z")
    row = next(row for row in site.deliveries.for_announcement(records.announcement_id(NEXT_KEY)))
    assert done.added == ["old-maps"] and done.left_out == {"tide-tables": "already sent in an earlier issue"} and row["state"] == "ready"


def test_an_entry_a_person_pinned_in_the_next_issue_stays_when_the_late_one_is_sent():
    site = _with_records("tide-tables")
    site.run()
    site.run(now="2026-11-24T09:00:00Z")
    row = next(row for row in site.deliveries.for_announcement(records.announcement_id(NEXT_KEY)))
    Assembly(site.deliveries).pin(row["id"], "tide-tables", replaces=1, by="ada", now=NOW)
    _send(site, KEY, "2026-11-24T10:00:00Z")
    assert _slots(site, NEXT_KEY) == ["tide-tables"]


def test_the_next_issue_does_not_start_while_an_approved_one_is_about_to_go():
    site = _with_records("tide-tables")
    site.run()
    site.deliveries.approve(issue(site), version=1, by="ryan", now=NOW)
    (done,) = site.run(now="2026-11-23T09:00:00Z")   # the list's tick, at the moment the approved issue goes
    assert done.code == "earlier_issue_going" and site.announcements.by_dedupe_key(NEXT_KEY) is None and issue(site)["state"] == "ready"


PAGE_ADDRESS = f"{ORIGIN}/issues/5c153da7/2026-w48/"


def site_with_a_landing_page(**changes):
    site = Site(lists=document(issueType="newsletter_issue", archiveSection="issues", **changes))
    site.pages = []
    site.services.landing_page = lambda entry, key, title, now: PAGE_ADDRESS
    site.services.write_landing_page = lambda entry, key, markus, now: site.pages.append(markus)
    return site


def test_the_landing_page_carries_each_story_as_the_email_does_with_the_emails_own_intro():
    import dataclasses

    site = site_with_a_landing_page()
    site.qualified = [dataclasses.replace(story("tide-tables", 5), paragraph="The tables are out."), story("slow-water", 3)]
    site.run()
    page = site.pages[-1]
    assert page.startswith("2 stories from the past week.") and "## In your email" in page
    assert f"### [Tide Tables]({ORIGIN}/tide-tables)\n\nAbout tide-tables. The tables are out." in page
    assert "Also this issue" not in page


def test_a_story_whose_address_changed_keeps_one_entry_linked_by_its_current_address_and_is_never_listed_twice():
    import dataclasses

    site = site_with_a_landing_page()
    site.qualified = [story("tide-tables", 5), story("slow-water", 4)]
    site.run()
    moved = f"{ORIGIN}/articles/tide-tables-renamed"
    site.qualified = [dataclasses.replace(story("tide-tables", 5), url=moved), story("slow-water", 4)]
    (done,) = site.run()
    text = site.deliveries.text(issue(site))
    assert f"({moved})" in text and f"({ORIGIN}/tide-tables)" not in text and done.version == 2
    page = site.pages[-1]
    assert page.count("Tide Tables") == 1 and f"({moved})" in page and "Also this issue" not in page


def test_the_stories_left_out_for_size_are_on_the_page_in_the_same_form_and_none_is_in_both_lists():
    import dataclasses

    site = site_with_a_landing_page(maxEmailBytes=12_000)
    long_words = "A long account of what happened. " * 120
    site.qualified = [dataclasses.replace(story(name, 5 if index < 3 else 4), paragraph=long_words) for index, name in enumerate(["tide-tables", "slow-water", "deep-time", "old-maps"])]
    site.run()
    site.run()
    page = site.pages[-1]
    kept, left = page.split("## Also this issue")[0], page.split("## Also this issue")[1]
    assert kept.count("### [") >= 1 and left.count("### [") >= 1 and "![" not in left.split("###")[0]
    titles = ("Tide Tables", "Slow Water", "Deep Time", "Old Maps")
    assert [title for title in titles if title in kept and title in left] == [] and [title for title in titles if title in kept or title in left] == list(titles)


def test_a_refill_repoints_a_persons_or_pinned_slot_at_the_same_storys_current_page_and_changes_nothing_else():
    import dataclasses

    site = Site()
    old = f"{ORIGIN}/posts/a1b2c3d4/draft-title"
    new = f"{ORIGIN}/posts/a1b2c3d4/proper-title"
    site.qualified = [dataclasses.replace(story("tide-tables", 5), url=old), dataclasses.replace(story("slow-water", 4), url=f"{ORIGIN}/posts/e5f6a7b8/water")]
    site.run()
    documents = site.deliveries
    row = issue(site)
    Assembly(documents).rewrite(row["id"], "tide-tables", f"[My words]({old}) A person wrote this.", replaces=1, by="ada", url=old, now=NOW)
    Assembly(documents).pin(row["id"], "slow-water", replaces=2, by="ada", now=NOW)
    site.qualified = [dataclasses.replace(story("tide-tables", 5), url=new), dataclasses.replace(story("slow-water", 4), url=f"{ORIGIN}/posts/e5f6a7b8/renamed-water")]
    site.run()
    text = site.deliveries.text(issue(site))
    assert f"[My words]({new}) A person wrote this." in text
    assert f"/posts/e5f6a7b8/renamed-water" in text and f"{old})" not in text


def test_a_link_a_person_pointed_somewhere_else_is_not_repointed():
    import dataclasses

    site = Site()
    site.qualified = [story("tide-tables", 5)]
    site.run()
    row = issue(site)
    Assembly(site.deliveries).rewrite(row["id"], "tide-tables", "[Their pick](https://elsewhere.example/their-page) Words.", replaces=1, by="ada", url="https://elsewhere.example/their-page", now=NOW)
    site.qualified = [dataclasses.replace(story("tide-tables", 5), url=f"{ORIGIN}/posts/a1b2c3d4/proper-title")]
    site.run()
    assert "[Their pick](https://elsewhere.example/their-page) Words." in site.deliveries.text(issue(site))

# --- who decides how an issue is approved ----------------------------------------------------------------------------------------------------------------


def run_with_announce_rung(site, announce_rung, newsletter_rung="draft"):
    return assembler.assemble(site.services, policy_rung=lambda list_id: newsletter_rung, announce_rung=lambda list_id: announce_rung, now=NOW)


def approval_of_issue(list_rung, announce_rung, newsletter_rung="draft"):
    site = Site(lists=document(rung=list_rung) if list_rung else document_without_rung(), qualified=[story("tide-tables")])
    run_with_announce_rung(site, announce_rung, newsletter_rung)
    return issue(site)["approval"]


def document_without_rung():
    entry = {"name": "Weekly", "cadence": "weekly", "sendAt": {"day": "monday", "time": "04:00"}, "timeZone": "America/New_York",
             "rule": {"sections": [], "types": [], "tags": [], "minStars": 3}, "workingDocument": "delivery", "template": "roundup", "agent": "assembler"}
    return validate_document({"schemaVersion": 1, "lists": {"weekly": entry}})


def test_an_issue_goes_on_its_own_when_the_sites_announce_review_allows_it_and_a_person_set_the_lists_rung_even_though_the_assembler_only_drafts():
    assert approval_of_issue("publish_soft", "publish_soft", newsletter_rung="draft") == records.SOFT


def test_a_list_can_only_narrow_the_sites_review_never_widen_it():
    assert approval_of_issue("publish_soft", "prepare") == records.HARD
    assert approval_of_issue("prepare", "publish_soft") == records.HARD


def test_a_list_that_names_no_rung_is_released_by_a_person_whatever_the_site_allows():
    assert approval_of_issue(None, "publish_soft") == records.HARD
    assert approval_of_issue(None, "publish_auto") == records.HARD


def test_without_a_site_review_given_an_issue_is_released_by_a_person():
    site = Site(lists=document(rung="publish_soft"), qualified=[story("tide-tables")])
    site.run(rung="draft")
    assert issue(site)["approval"] == records.HARD


def test_the_assemblers_own_rung_still_decides_whether_it_writes_anything():
    site = Site(lists=document(rung="publish_soft"), qualified=[story("tide-tables")])
    (done,) = run_with_announce_rung(site, "publish_soft", newsletter_rung="propose")
    assert done.code == "rung_below_draft" and site.announcements.by_dedupe_key(KEY) is None


def announce_rung_under(entry):
    from papyrus_content.agent_policy.resolve import PolicyState

    run = SimpleNamespace(policy=PolicyState(3, {"schemaVersion": 1, "site": {}, "agents": {"announce": entry}}))
    return assembler.announce_rung_of(run)("weekly")


def test_the_sites_review_is_read_from_the_announce_responsibility_for_the_lists_email():
    assert announce_rung_under({"rung": "publish_soft"}) == "publish_soft"
    assert announce_rung_under({"rung": "prepare"}) == "prepare"


def test_when_announcing_is_off_or_paused_an_issue_is_released_by_a_person():
    assert announce_rung_under({"rung": "off"}) == "prepare"
    assert announce_rung_under({"rung": "publish_soft", "paused": True, "pausedReason": "Checking"}) == "prepare"


def test_a_site_with_no_announce_policy_at_all_releases_issues_by_a_person():
    from papyrus_content.agent_policy.resolve import PolicyState

    run = SimpleNamespace(policy=PolicyState(0, {"schemaVersion": 1, "site": {}, "agents": {}}))
    assert assembler.announce_rung_of(run)("weekly") == "prepare"


def test_an_issue_whose_every_story_was_sent_before_finishes_with_no_words_and_no_landing_page_and_a_story_that_arrives_later_still_fills_it():
    site = site_with_a_landing_page()
    site.qualified = [story("tide-tables")]
    site.backend.add_story("tide-tables", stars=4)
    site.run()
    _send(site, KEY, "2026-11-23T10:00:00Z")
    site.services.already_sent = lambda list_id, key, lineages: issue_story.already_sent(site.backend, site.announcements, list_id, key, lineages)
    pages_before = len(site.pages)

    (done,) = site.run(now="2026-11-24T09:00:00Z")

    row = next(row for row in site.deliveries.for_announcement(records.announcement_id(NEXT_KEY)))
    assert done.code == assembler.NOTHING_NEW_CODE and done.note == assembler.NO_STORY_SURVIVED and done.left_out == {"tide-tables": "already sent in an earlier issue"}
    assert row["state"] == "drafted" and not site.deliveries.text(row) and len(site.pages) == pages_before
    assert assembler.declaration([done])["run_outcome"] == "nothing"

    site.qualified.append(story("old-maps"))
    site.backend.add_story("old-maps", stars=4)
    (filled,) = site.run(now="2026-11-25T09:00:00Z")
    assert filled.added == ["old-maps"] and len(site.pages) == pages_before + 1


def two_lists_document():
    only = document()["lists"]["weekly"]
    return validate_document({"schemaVersion": 1, "lists": {"alpha": {**only, "name": "Alpha"}, "weekly": only}})


def test_a_list_that_fails_does_not_stop_the_lists_after_it_and_the_run_still_says_it_failed():
    site = Site(lists=two_lists_document(), qualified=[story("tide-tables")])

    def rung(list_id):
        if list_id == "alpha":
            raise records.RecordError("alpha could not be read")
        return "prepare"

    with pytest.raises(records.RecordError, match="alpha could not be read"):
        assembler.assemble(site.services, policy_rung=rung, now=NOW)

    assert issue(site)["state"] == "ready" and _slots(site, KEY) == ["tide-tables"]


def test_when_several_lists_fail_the_run_names_each_and_the_lists_that_could_be_done_are_done():
    lists = two_lists_document()
    lists["lists"]["beta"] = {**lists["lists"]["weekly"], "name": "Beta"}
    site = Site(lists=lists, qualified=[story("tide-tables")])

    def rung(list_id):
        if list_id in ("alpha", "beta"):
            raise records.RecordError(f"{list_id} could not be read")
        return "prepare"

    with pytest.raises(assembler.AssemblerError) as raised:
        assembler.assemble(site.services, policy_rung=rung, now=NOW)

    assert "alpha: alpha could not be read" in str(raised.value) and "beta: beta could not be read" in str(raised.value)
    assert _slots(site, KEY) == ["tide-tables"]


def test_a_story_in_the_issue_with_no_picture_raises_one_flag_that_says_why_and_a_story_with_one_raises_none():
    from dataclasses import replace

    from papyrus_content.announcements.attempts import flag_id
    from papyrus_content.review_requests import ReviewError, get_review

    picture = '![x](https://machines.example/assets/responsive/assets/a/cover-1366.png "1366x768")'
    site = Site(qualified=[replace(story("tide-tables", 3), picture=picture), replace(story("slow-water", 5), picture_problem="the Story has no cover picture")])
    site.run()
    row = issue(site)
    flag = get_review(site.deliveries.client, flag_id(row["id"], "no picture: slow-water"))
    assert "Slow Water has no picture: the Story has no cover picture" in flag["reason"]
    with pytest.raises(ReviewError):
        get_review(site.deliveries.client, flag_id(row["id"], "no picture: tide-tables"))
    site.run()
    assert get_review(site.deliveries.client, flag_id(row["id"], "no picture: slow-water"))["reason"] == flag["reason"]
