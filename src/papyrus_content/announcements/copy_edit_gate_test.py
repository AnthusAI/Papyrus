from __future__ import annotations

import pytest

from .copy_edit_gate import CHECK_COULD_NOT_RUN, CopyEdit, problems_of, words_without_links
from .link_guard import VerifiedShare
from .post import tagged_link
from .x_runner import COPY_EDIT_BLOCKED_CODE, HandoffBlocked, _GuardedTransport

CANONICAL = "https://example.test/articles/abcd1234/a-story/"
SHARE = VerifiedShare(canonical_url=CANONICAL, image=None, title="A story") if "title" in VerifiedShare.__dataclass_fields__ else None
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


def test_every_post_of_a_thread_is_checked_on_its_own_and_numbered():
    checked = []

    def check(arguments, services, prepared=None):
        checked.append(arguments["body"])
        return {"findings": [{"status": "violation", "message": "Broken."}] if "bad" in arguments["body"] else []}

    edit = CopyEdit(store=object(), services=object(), check=check)
    edit._pack_and_context = lambda section, language: ({}, {"language": "en"}, {})
    assert edit.problems(["good one", "a bad one"], "news") == ["Post 2: Broken."]
    assert checked == ["good one", "a bad one"]


def test_a_check_that_cannot_run_is_a_problem_and_never_a_pass():
    edit = CopyEdit(store=object(), services=object(), check=lambda *a, **k: {})

    def cannot_run(section, language):
        raise RuntimeError("editorial checks are off")

    edit._pack_and_context = cannot_run
    problems = edit.problems_or_held(["words"])
    assert len(problems) == 1 and problems[0].startswith(CHECK_COULD_NOT_RUN) and "editorial checks are off" in problems[0]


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
