import json

import boto3
import pytest

from .. import reference_images
from ..command_registry import BY_PATH, BY_ROUTE
from ..command_runner import InvalidArgument, Principal, StaffReads, ToolError, ToolForbidden, run_command
from ..operator_errors import GraphQLRequestError, GraphQLTimeoutError
from . import B07
from .audit import audit_captured
from .roles import EDITOR

EDITOR_PERSON = Principal("staff", "ed@example.test")
EDITOR_AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ed@example.test")
OPERATOR = Principal("staff", "operator", is_operator=True)
WORDS = B07.ENRICH_IMAGES_WORDS


class SiteWithAStaffDoor:
    """A fake site: the two listings an editor may read, the staff door, the title correction and the card refresh. Any other write is an error."""

    endpoint = "https://api.example.test/graphql"
    tenant_id = None

    def __init__(self, count=1, previewed=(), answers=None, refresh_answer=None):
        self.references = [{"id": f"ref-{number}", "lineageId": f"ref-{number}", "versionState": "current", "corpusId": "papers", "title": f"https://example.test/{number}",
                            "sourceUri": f"https://example.test/{number}"} for number in range(1, count + 1)]
        self.previewed, self.answers = previewed, answers or {}
        self.door_calls, self.titles, self.card_refreshes = [], [], []
        self.refresh_answer = refresh_answer or {"ok": True, "changed": ["cardImage"]}

    def list_records(self, model, *, fields, page_size):
        return list(self.references) if model == "Reference" else [{"role": "preview", "referenceVersionKey": f"reference#{name}"} for name in self.previewed]

    def graphql(self, query, variables=None):
        if "correctReferenceCapture(" in query:
            request = json.loads(variables["input"])
            if "refreshCard" in request:
                self.card_refreshes.append(request)
                if isinstance(self.refresh_answer, Exception):
                    raise self.refresh_answer
                return {"correctReferenceCapture": json.dumps(self.refresh_answer)}
            self.titles.append(request)
            return {"correctReferenceCapture": json.dumps({"ok": True, "changed": True})}
        assert "staffOperation(" in query, query
        fields = json.loads(variables["input"])
        self.door_calls.append({**variables, "input": fields})
        answer = self.answers.get(fields["referenceId"], {"ok": True, "result": {"action": "would-write" if "dryRun" in fields else "written", "withImage": True,
                                                                                 "pageTitle": "The real title", "cardCopiesDiffer": False}})
        if isinstance(answer, Exception):
            raise answer
        return {"staffOperation": json.dumps(answer)}


@pytest.fixture(autouse=True)
def poisoned_aws_and_page_reads(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("A moved verb reached AWS or read a page itself.")

    for name in ("client", "resource", "Session"):
        monkeypatch.setattr(boto3, name, refuse)
    monkeypatch.setattr(reference_images, "explore", refuse)
    monkeypatch.delenv("PAPYRUS_GRAPHQL_AUTH", raising=False)


def run(principal, site, *, through=None, **arguments):
    staff = StaffReads(site)
    staff.site_admin = False
    staff.available_commands = frozenset({WORDS})
    if through:
        staff.through = through
    return run_command(principal, WORDS, arguments, staff=staff)


def test_the_verb_is_for_editors_and_keeps_its_flags():
    assert B07.MOVED[WORDS].least_role == EDITOR and B07.MOVED[WORDS].offered_on_shared_stack is False
    assert set(BY_ROUTE[BY_PATH[tuple(WORDS.split())].route].optional) == {"corpus", "limit", "refresh", "dryRun"}


def test_both_surfaces_print_the_line_it_always_printed():
    answers = [run(EDITOR_PERSON, SiteWithAStaffDoor(2, previewed=("ref-2",)), through=through) for through in ("cli", None)]
    assert answers[0] == answers[1]
    assert answers[0] == {"text": "references\tenrich-images\tconsidered=2\talreadyHave=1\twithImage=1\twithoutImage=0\tfailed=0\twritten=1\n", "exitCode": 0}


def test_a_dry_run_asks_the_door_to_write_nothing_and_says_so():
    site = SiteWithAStaffDoor()
    answer = run(EDITOR_PERSON, site, dryRun=True)
    assert site.door_calls[0]["input"] == {"referenceId": "ref-1", "dryRun": "true"} and site.titles == []
    assert answer["text"].endswith("withImage=1\twithoutImage=0\tfailed=0\twritten=0\tdry-run\n")


def test_a_refresh_asks_again_for_a_reference_that_has_a_preview_and_each_call_is_a_new_request():
    site = SiteWithAStaffDoor(2, previewed=("ref-1",))
    run(EDITOR_PERSON, site, refresh=True)
    assert [call["input"] for call in site.door_calls] == [{"referenceId": "ref-1", "refresh": "true"}, {"referenceId": "ref-2", "refresh": "true"}]
    assert len({call["requestId"] for call in site.door_calls}) == 2 and {call["op"] for call in site.door_calls} == {"reference.preview"}


def test_an_address_for_a_title_takes_the_pages_title_as_the_callers_own_request():
    site = SiteWithAStaffDoor(2)
    site.references[1]["title"] = "A title a person wrote"
    run(EDITOR_PERSON, site)
    assert site.titles == [{"referenceId": "ref-1", "pageTitle": "The real title"}]


def test_an_agent_is_declared_to_the_door_and_the_record_names_its_person():
    site = SiteWithAStaffDoor()
    with audit_captured() as records:
        run(EDITOR_AGENT, site)
    assert site.door_calls[0]["actorKind"] == "agent"
    assert (records[0]["person"], records[0]["agentSubject"], records[0]["outcome"]) == ("ed@example.test", "agent-1", "done")
    person_site = SiteWithAStaffDoor()
    run(EDITOR_PERSON, person_site)
    assert person_site.door_calls[0]["actorKind"] == "person"


def test_one_bad_page_does_not_stop_the_others():
    site = SiteWithAStaffDoor(5, answers={"ref-1": {"ok": True, "result": {"action": "page-unreadable"}}, "ref-2": {"ok": False, "error": "failed", "message": "no"},
                                          "ref-3": GraphQLTimeoutError("no answer"), "ref-4": GraphQLRequestError("Execution timed out.")})
    assert "withImage=1\twithoutImage=0\tfailed=4\twritten=1" in run(EDITOR_PERSON, site)["text"]


@pytest.mark.parametrize("code,error", [("not_authorized", ToolForbidden), ("newsroom_on_hold", ToolError), ("not_available", ToolError)])
@pytest.mark.parametrize("through", ["cli", None])
def test_a_refusal_that_covers_every_reference_stops_the_run_and_is_passed_on(code, error, through):
    site = SiteWithAStaffDoor(3, answers={"ref-1": {"ok": False, "error": code, "message": "The door's own words."}})
    with pytest.raises(error, match="The door's own words"):
        run(EDITOR_PERSON, site, through=through)
    assert len(site.door_calls) == 1


CARD_IS_BEHIND = {"ok": True, "result": {"action": "written", "withImage": True, "pageTitle": None, "cardCopiesDiffer": True}}


@pytest.mark.parametrize("through", ["cli", None])
def test_a_card_that_no_longer_matches_is_refreshed_and_nothing_is_said(through, capsys):
    site = SiteWithAStaffDoor(2, answers={"ref-1": CARD_IS_BEHIND})
    answer = run(EDITOR_PERSON, site, through=through)
    assert site.card_refreshes == [{"referenceId": "ref-1", "refreshCard": True}]
    assert not answer.get("errorText") and capsys.readouterr().err == "" and answer["exitCode"] == 0


def test_the_command_line_says_on_stderr_that_a_card_refresh_failed(capsys):
    answer = run(EDITOR_PERSON, SiteWithAStaffDoor(answers={"ref-1": CARD_IS_BEHIND}, refresh_answer={"ok": False}), through="cli")
    assert "backfill-public-fields" in capsys.readouterr().err and answer["exitCode"] == 0


def test_a_dry_run_refreshes_no_card():
    would_differ = {"ok": True, "result": {**CARD_IS_BEHIND["result"], "action": "would-write"}}
    site = SiteWithAStaffDoor(answers={"ref-1": would_differ})
    run(EDITOR_PERSON, site, dryRun=True)
    assert site.card_refreshes == []


@pytest.mark.parametrize("refresh_answer", [{"ok": False, "errors": [{"code": "correction-rejected", "message": "Unsupported correction fields"}]},
                                            GraphQLRequestError("Not Authorized"), GraphQLTimeoutError("no answer")])
def test_a_card_refresh_that_fails_is_said_so_and_changes_neither_the_counts_nor_the_exit_code(refresh_answer):
    answer = run(EDITOR_PERSON, SiteWithAStaffDoor(answers={"ref-1": CARD_IS_BEHIND}, refresh_answer=refresh_answer))
    assert answer["errorText"].startswith("1 References") and "backfill-public-fields" in answer["errorText"]
    assert answer["exitCode"] == 0 and "failed=0\twritten=1" in answer["text"]


def test_a_hosted_call_is_bounded_and_the_command_line_is_not():
    hosted, line = SiteWithAStaffDoor(8), SiteWithAStaffDoor(8)
    run(EDITOR_PERSON, hosted)
    run(EDITOR_PERSON, line, through="cli")
    assert (len(hosted.door_calls), len(line.door_calls)) == (B07.LONGEST_HOSTED_BATCH_OF_PREVIEWS, 8)
    with pytest.raises(InvalidArgument, match="at most 5"):
        run(EDITOR_PERSON, SiteWithAStaffDoor(), limit=6)


def test_the_aws_lane_on_the_command_line_runs_the_function_it_always_ran(monkeypatch):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_AUTH", "iam")
    written = []
    monkeypatch.setattr(reference_images, "references_enrich_images", lambda flags: written.append(flags))
    site = SiteWithAStaffDoor()
    assert run(OPERATOR, site, through="cli", limit=2)["exitCode"] == 0
    assert written == [["--limit", "2"]] and site.door_calls == []
    hosted = SiteWithAStaffDoor()
    run(EDITOR_PERSON, hosted)
    assert len(hosted.door_calls) == 1


class SiteWithManyReferencesThatReadsPagesAndIndexes(SiteWithAStaffDoor):
    """The reads a bounded run may make: a page of References at a time, and the preview attachments of one Reference. A whole-table listing is an error."""

    def __init__(self, count, previewed=()):
        super().__init__(count, previewed=previewed)
        self.page_reads, self.index_reads = [], []

    def list_records(self, model, *, fields, page_size):
        raise AssertionError(f"A run with --limit listed every {model} row.")

    def iter_record_pages(self, model, *, page_size, fields=None):
        assert model == "Reference"
        for start in range(0, len(self.references), page_size):
            self.page_reads.append(page_size)
            yield self.references[start:start + page_size]

    def list_by_index(self, index_name, key_value, **options):
        self.index_reads.append((index_name, key_value))
        return [{"role": "preview", "referenceVersionKey": key_value}] if key_value.removeprefix("reference#") in self.previewed else []


def test_a_one_item_dry_run_on_a_large_site_reads_one_small_page_and_asks_the_door_once():
    site = SiteWithManyReferencesThatReadsPagesAndIndexes(5000)
    answer = run(EDITOR_PERSON, site, limit=1, dryRun=True)
    assert site.page_reads == [25] and site.index_reads == [("referenceAttachmentsByReferenceVersionAndSortKey", "reference#ref-1")]
    assert [call["input"] for call in site.door_calls] == [{"referenceId": "ref-1", "dryRun": "true"}]
    assert answer["text"] == "references\tenrich-images\tconsidered=1\talreadyHave=0\twithImage=1\twithoutImage=0\tfailed=0\twritten=0\tdry-run\n"
    assert site.titles == [] and site.card_refreshes == []


def test_a_limit_skips_the_references_that_have_a_preview_and_still_stops_at_the_limit():
    previewed = tuple(f"ref-{number}" for number in range(1, 31))
    site = SiteWithManyReferencesThatReadsPagesAndIndexes(5000, previewed=previewed)
    answer = run(EDITOR_PERSON, site, limit=2, dryRun=True)
    assert [call["input"]["referenceId"] for call in site.door_calls] == ["ref-31", "ref-32"]
    assert site.page_reads == [25, 25] and len(site.index_reads) == 32
    assert "considered=32\talreadyHave=30\twithImage=2" in answer["text"]


def test_a_refresh_with_a_limit_asks_no_index_because_it_asks_for_every_preview_again():
    site = SiteWithManyReferencesThatReadsPagesAndIndexes(100, previewed=("ref-1",))
    run(EDITOR_PERSON, site, limit=2, refresh=True, dryRun=True)
    assert site.index_reads == [] and [call["input"]["referenceId"] for call in site.door_calls] == ["ref-1", "ref-2"]
