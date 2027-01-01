from __future__ import annotations

import pytest

from .copy_edit_gate import CHECK_COULD_NOT_RUN, CopyEdit, problems_of, words_without_links
from .link_guard import VerifiedShare
from .post import tagged_link
from .x_runner import COPY_EDIT_BLOCKED_CODE, HandoffBlocked, _GuardedTransport

CANONICAL = "https://example.test/articles/abcd1234/a-story/"
SHARE = VerifiedShare(canonical_url=CANONICAL, image={"url": "https://example.test/cover.png"}, title="A story")
LINKED_TEXT = "A post about a study.\n\n" + tagged_link(CANONICAL)


class RecordingTransport:
    def __init__(self):
        self.submitted = []

    def submit(self, row, text, event_id):
        self.submitted.append(text)


def guarded(transport, copy_edit):
    return _GuardedTransport(transport, guard=lambda row, text: SHARE, require_image=lambda: False, before_submit=lambda row: None, copy_edit=copy_edit)


def test_only_violations_are_problems_and_each_names_the_words_it_found():
    result = {"findings": [{"status": "violation", "message": "No closing saying.", "excerpt": "The symptoms never changed."},
                           {"status": "review", "message": "Maybe vague."}]}
    assert problems_of(result) == ['No closing saying. ("The symptoms never changed.")']
    assert problems_of(result, post_number=2)[0].startswith("Post 2: ")


def test_the_link_is_not_part_of_the_words_that_are_checked():
    assert words_without_links(LINKED_TEXT) == "A post about a study."


class StoreWithRules:
    def __init__(self, scopes):
        self.scopes = scopes
        self._tenant_id = "alpha"

    def list_policies(self):
        return [{"scope": scope, "enabled": True} for scope in self.scopes]


def edit_over(scopes, check=lambda *a, **k: {"findings": []}):
    edit = CopyEdit(store=StoreWithRules(scopes), services=object(), check=check, sleep=lambda seconds: None)
    edit._pack_and_context = lambda section, language: ({}, {"language": "en"}, {})
    return edit


def test_a_site_with_no_announcement_rules_holds_the_post_and_says_so():
    problems = edit_over(["publication"]).problems_or_held(["words"])
    assert len(problems) == 1 and "no announcement rules were found for alpha" in problems[0]


def test_each_check_records_how_many_announcement_rules_were_applied_and_for_which_site():
    edit = edit_over(["announcements", "announcements", "publication"])
    assert edit.problems_or_held(["one", "two"]) == []
    assert edit.last_applied == {"rulesApplied": 2, "rulesFromSite": "alpha", "posts": 2}


def test_every_post_of_a_thread_is_checked_on_its_own_and_numbered():
    checked = []

    def check(arguments, services, prepared=None):
        checked.append(arguments["body"])
        return {"findings": [{"status": "violation", "message": "Broken."}] if "bad" in arguments["body"] else []}

    edit = edit_over(["announcements"], check)
    assert edit.problems(["good one", "a bad one"], "news") == ["Post 2: Broken."]
    assert checked == ["good one", "a bad one"]


def test_a_check_that_cannot_run_is_a_problem_and_never_a_pass():
    pauses = []
    edit = CopyEdit(store=object(), services=object(), check=lambda *a, **k: {}, sleep=pauses.append)

    def cannot_run(section, language):
        raise RuntimeError("editorial checks are off")

    edit._pack_and_context = cannot_run
    problems = edit.problems_or_held(["words"])
    assert len(pauses) == 2
    assert len(problems) == 1 and problems[0].startswith(CHECK_COULD_NOT_RUN) and "editorial checks are off" in problems[0]


def test_a_check_that_is_briefly_down_is_tried_again_before_anything_is_held():
    outcomes = [RuntimeError("model busy"), {"findings": []}]

    def check(arguments, services, prepared=None):
        outcome = outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    pauses = []
    edit = CopyEdit(store=StoreWithRules(["announcements"]), services=object(), check=check, sleep=pauses.append)
    edit._pack_and_context = lambda section, language: ({}, {"language": "en"}, {})
    assert edit.problems_or_held(["words"]) == [] and len(pauses) == 1


def test_words_with_a_problem_are_not_handed_to_the_channel():
    transport = RecordingTransport()
    with pytest.raises(HandoffBlocked) as blocked:
        guarded(transport, lambda row, posts: ["Closes on a saying"]).submit({"id": "d1"}, LINKED_TEXT, "event-1")
    assert COPY_EDIT_BLOCKED_CODE in str(blocked.value) and "Nothing was sent" in str(blocked.value)
    assert transport.submitted == []


def test_words_that_pass_the_copy_edit_go_on_to_the_link_guard_and_the_channel():
    transport = RecordingTransport()
    seen = []
    guarded(transport, lambda row, posts: seen.append(posts) or []).submit({"id": "d1"}, LINKED_TEXT, "event-1")
    assert seen == [[LINKED_TEXT]] and len(transport.submitted) == 1


def link_post_thread_transport(verified_title, link_post_words):
    from . import thread

    posts = [thread.Post("lead", "Lead.", {"source": "a.png"}), thread.Post(thread.LINK_POST, link_post_words + tagged_link(CANONICAL), None)]
    transport = RecordingTransport()
    transport.supports_threads = lambda: True
    share = VerifiedShare(canonical_url=CANONICAL, image={"url": "x"}, title=verified_title)
    guard = _GuardedTransport(transport, guard=lambda row, text: share, require_image=lambda: False, before_submit=lambda row: None)
    return guard, posts


def test_a_link_post_with_an_old_title_is_not_sent(monkeypatch):
    from . import thread

    guard, posts = link_post_thread_transport("The New Title", "The Old Title: ")
    monkeypatch.setattr(thread, "posts_of", lambda row, text: posts)
    monkeypatch.setattr(thread, "is_thread", lambda row: True)
    with pytest.raises(HandoffBlocked) as blocked:
        guard.submit({"id": "d1"}, "ignored", "event-1")
    assert "The New Title" in str(blocked.value) and "Nothing was sent" in str(blocked.value)


def test_a_link_post_with_the_current_title_or_none_passes_the_title_check(monkeypatch):

    for words in ("The New Title: ", ""):
        guard, posts = link_post_thread_transport("The New Title", words)
        guard._link_post_title_is_current(posts[-1], SHARE.__class__(canonical_url=CANONICAL, image=None, title="The New Title"))


def test_a_person_may_release_a_post_the_copy_edit_held_and_only_that_version_skips_the_check():
    from .copy_edit_gate import COPY_EDIT_RELEASED, held_by_copy_edit, released_over_copy_edit

    held = {"state": "blocked", "blockedReason": f"{COPY_EDIT_BLOCKED_CODE}: Post 1: broken"}
    assert held_by_copy_edit(held)
    released = {"state": "ready", "approvalPolicy": f"{COPY_EDIT_RELEASED} ellie", "approvedVersion": 3, "version": 3}
    assert released_over_copy_edit(released)
    assert not released_over_copy_edit({**released, "version": 4})
    assert not released_over_copy_edit({**released, "approvalPolicy": "set for this Delivery by ellie"})


class StubDeliveries:
    changes = []

    def __init__(self, client, timers=None):
        pass

    def get(self, delivery):
        return {"id": delivery, "state": "blocked", "blockedReason": f"{COPY_EDIT_BLOCKED_CODE}: Post 1: broken", "textKey": "k", "version": 2, "approvedVersion": 2}

    def is_approved(self, row):
        return True

    def change_approval(self, row, approval, *, by, now=None):
        StubDeliveries.changes.append((approval, by))
        return {"id": row["id"]}


def release_with(monkeypatch, caller, arguments):
    from . import deliveries, review_handlers

    monkeypatch.setattr(deliveries, "Deliveries", StubDeliveries)
    monkeypatch.setattr(review_handlers, "_publication", lambda client: "pub")
    StubDeliveries.changes = []
    return review_handlers.release(object(), {"delivery": "d1", **arguments}, caller, policy=None)


def test_an_agent_cannot_release_a_post_the_copy_edit_held_without_a_persons_quote(monkeypatch):
    from papyrus_content.images.handlers import Caller, ImageOperationError

    with pytest.raises(ImageOperationError):
        release_with(monkeypatch, Caller(kind="agent", subject="announce-agent"), {})
    assert StubDeliveries.changes == []


def test_a_person_releases_a_held_post_and_the_release_names_them(monkeypatch):
    from papyrus_content.images.handlers import Caller

    release_with(monkeypatch, Caller(kind="person", subject="ellie"), {})
    assert StubDeliveries.changes == [("none", "ellie")]


def test_a_judgment_lane_that_did_not_finish_means_the_words_were_not_checked_and_the_post_is_held():
    result = {"findings": [], "lanes": {"rules": {"status": "ran"}, "classifier": {"status": "unavailable", "reason": "no model key"}}}
    edit = CopyEdit(store=StoreWithRules(["announcements"]), services=object(), check=lambda *a, **k: result, sleep=lambda seconds: None)
    edit._pack_and_context = lambda section, language: ({}, {"language": "en"}, {})
    problems = edit.problems_or_held(["words"])
    assert len(problems) == 1 and problems[0].startswith(CHECK_COULD_NOT_RUN) and "classifier lane unavailable" in problems[0]


def test_lanes_that_ran_or_were_turned_off_by_the_site_are_not_a_problem():
    result = {"findings": [], "lanes": {"rules": {"status": "ran"}, "classifier": {"status": "disabled"}}}
    edit = CopyEdit(store=StoreWithRules(["announcements"]), services=object(), check=lambda *a, **k: result)
    edit._pack_and_context = lambda section, language: ({}, {"language": "en"}, {})
    assert edit.problems(["words"]) == []


def test_a_decision_model_key_that_cannot_be_read_holds_the_words():
    def no_key():
        raise RuntimeError("the shared key could not be read")

    edit = CopyEdit(store=StoreWithRules(["announcements"]), services=object(), check=lambda *a, **k: {"findings": []}, sleep=lambda seconds: None, prepare=no_key)
    problems = edit.problems_or_held(["words"])
    assert len(problems) == 1 and "the shared key could not be read" in problems[0]


def test_a_check_that_starts_its_own_event_loop_still_runs_when_the_send_step_is_inside_a_running_loop():
    import asyncio

    async def a_check_the_way_the_classifier_lane_runs_its_jobs(*arguments, **keywords):
        return {"findings": [{"status": "violation", "message": "No closing saying."}]}

    def check_that_starts_its_own_loop(*arguments, **keywords):
        return asyncio.run(a_check_the_way_the_classifier_lane_runs_its_jobs())

    edit = edit_over(["announcements"], check=check_that_starts_its_own_loop)

    async def the_send_step_inside_the_procedure_runner():
        return edit.problems_or_held(["words"])

    assert asyncio.run(the_send_step_inside_the_procedure_runner()) == ["No closing saying."]
