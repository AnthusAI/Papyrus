import io
import json
import types

import pytest

from .. import command_registry
from .. import grammar_cli
from ..command_registry import PARITY
from ..command_runner import InvalidArgument, Principal, ToolForbidden
from ..story_provenance import editing_as
from .audit import audit_captured

PERSON = Principal("staff", "ed@example.test")
AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ed@example.test")
INSTRUCTION = {"onInstructionOf": "Ada", "quote": "repair it"}
MOVED_WORDS = ("stories list-link-problems", "stories measure-text", "stories correct-translation", "stories import-edition",
               "stories raise-rating-review", "stories repair-versions", "stories link-references")
ADMIN_WORDS = ("stories repair-versions", "stories link-references")
LEFT_IN_THE_LEDGER = ("stories export-files", "stories fire-triggers", "stories repair-image-paths", "stories suggest-associations")


class SiteClient:
    def __init__(self, name):
        self.name, self.tenant_id = name, None
        self.requests = []

    def list_published_item_summaries(self):
        return []


def staff_of(*, admin, through="hosted", client=None):
    return types.SimpleNamespace(client=client or SiteClient("alice"), site_admin=admin, through=through, local_inputs={})


def handler_of(words):
    verb = next(verb for verb in command_registry.GRAMMAR if verb.words == words)
    return PARITY.handlers[verb.command.handler], verb


@pytest.fixture(autouse=True)
def boto3_is_poisoned(monkeypatch):
    import boto3

    def refuse(*args, **kwargs):
        raise AssertionError("a moved Story tool reached AWS")

    monkeypatch.setattr(boto3, "client", refuse)
    monkeypatch.setattr(boto3, "resource", refuse)
    monkeypatch.setattr(boto3.session, "Session", refuse)


def test_each_moved_verb_is_a_registered_editorial_command_and_no_wrapped_verb_is_left_for_it():
    for words in MOVED_WORDS:
        verb = next(verb for verb in command_registry.GRAMMAR if verb.words == words)
        assert not verb.cli_function and verb.route and verb.lane == "editorial", words
        assert words in command_registry.PARITY.declarations
    for words in LEFT_IN_THE_LEDGER:
        assert words not in command_registry.PARITY.declarations


def test_editors_run_the_single_story_verbs_and_only_admins_run_the_two_bulk_verbs():
    roles = {words: PARITY.declarations[words].least_role for words in MOVED_WORDS}
    assert {words for words, role in roles.items() if role == "admin"} == set(ADMIN_WORDS)
    assert {words for words, role in roles.items() if role == "editor"} == set(MOVED_WORDS) - set(ADMIN_WORDS)


@pytest.mark.parametrize("words", ADMIN_WORDS)
def test_an_editor_below_the_admin_verbs_is_refused_with_one_plain_message_and_it_is_recorded(words):
    handler, _ = handler_of(words)
    with audit_captured() as records, pytest.raises(ToolForbidden, match="is for the site's admin group"):
        handler(staff_of(admin=False), PERSON, **({"story": "s1"} if words.endswith("repair-versions") else {"body": "[]"}))
    assert records[-1]["outcome"] == "refused" and records[-1]["person"] == "ed@example.test" and records[-1]["role"] == "editor"


def test_repair_versions_runs_on_the_callers_client_as_a_dry_run_or_a_write_and_the_record_names_the_person_and_the_agent(monkeypatch):
    from .. import story_commands

    seen = []
    monkeypatch.setattr(story_commands, "repair_story_versions", lambda client, lineage, apply: seen.append((client.name, lineage, apply)) or [{"id": "v1", "versionNumber": 1}])
    handler, _ = handler_of("stories repair-versions")
    with audit_captured() as records:
        dry = handler(staff_of(admin=True, client=SiteClient("alice")), PERSON, story="s1", dryRun=True)
        wrote = handler(staff_of(admin=True, client=SiteClient("bob")), AGENT, story="s1", **INSTRUCTION)
        with pytest.raises(InvalidArgument, match="--on-instruction-of and --quote"):
            handler(staff_of(admin=True), AGENT, story="s1")
    assert seen == [("alice", "s1", False), ("bob", "s1", True)]
    assert "would change (dry run)" in dry["text"] and "updated" in wrote["text"] and wrote["exitCode"] == 0
    assert [(record["outcome"], record["actorKind"], record["onInstructionOf"]) for record in records] == [("done", "person", None), ("done", "agent", "Ada"), ("refused", "agent", None)]
    assert records[1]["person"] == "ed@example.test" and records[1]["agentSubject"] == "agent-1"


def test_measure_text_measures_a_draft_sent_as_text_and_refuses_the_inline_body_flag_no_longer_declared():
    handler, verb = handler_of("stories measure-text")
    answer = handler(staff_of(admin=False), PERSON, language="en", bodyFileText="One sentence here. Another one follows.", json=True)
    assert answer["json"]["ok"] is True and answer["exitCode"] == 0
    assert "body" not in verb.flags and "bodyFileText" in verb.flags


def test_list_link_problems_runs_on_the_callers_client(monkeypatch):
    from .. import concept_tags_commands

    seen = []
    monkeypatch.setattr(concept_tags_commands, "audit_story_links", lambda client, lineages: seen.append(client.name) or [])
    handler, _ = handler_of("stories list-link-problems")
    answer = handler(staff_of(admin=False, client=SiteClient("carol")), PERSON, json=True)
    assert seen == ["carol"] and answer["exitCode"] == 0


def test_correct_translation_reads_its_edits_from_text_and_runs_on_the_callers_client(monkeypatch):
    from ..localize import correct

    seen = {}

    def fake_correct(client, **arguments):
        seen.update(client=client.name, **arguments)
        return types.SimpleNamespace(record=None, changed=[], lineage="s1--es-419")

    monkeypatch.setattr(correct, "correct_translation", fake_correct)
    handler, _ = handler_of("stories correct-translation")
    answer = handler(staff_of(admin=False), PERSON, story="s1", language="es-419", editedBy="Pat", reason="Fix", dryRun=True, json=True,
                     body=json.dumps([{"from": "a", "to": "b"}]))
    assert seen["client"] == "alice" and seen["apply"] is False and seen["edited_by"] == "Pat" and answer["json"]["dryRun"] is True


def test_import_edition_takes_its_body_and_front_matter_as_text(monkeypatch):
    from .. import authored_editions

    seen = {}
    monkeypatch.setattr(authored_editions, "import_edition", lambda client, **arguments: seen.update(client=client.name, **arguments) or {"lineage": "s1--es"})
    handler, _ = handler_of("stories import-edition")
    answer = handler(staff_of(admin=False), PERSON, story="s1", language="es", writtenBy="Pat", authorKind="person", reason="Edition", dryRun=True,
                     bodyFileText="Cuerpo", frontMatterFileText="title: Titulo")
    assert seen["body"] == "Cuerpo" and seen["front_matter"] == "title: Titulo" and seen["apply"] is False and seen["client"] == "alice"
    assert json.loads(answer["text"])["dryRun"] is True


def test_import_edition_without_its_copy_says_which_text_is_missing():
    handler, _ = handler_of("stories import-edition")
    with pytest.raises(InvalidArgument, match="Missing the text for --body-file"):
        handler(staff_of(admin=False), PERSON, story="s1", language="es", writtenBy="Pat", authorKind="person", reason="Edition")


def test_raise_rating_review_raises_the_review_on_the_callers_client_and_a_dry_run_writes_nothing(monkeypatch):
    from .. import rating_handlers, rating_suggestions

    seen = []
    monkeypatch.setattr(rating_handlers, "_publication", lambda client: "site")
    monkeypatch.setattr(rating_suggestions, "raise_daily_review", lambda client, day, entries, raised_by: seen.append((client.name, day, raised_by)) or {"id": "rq1", "reason": "r", "state": "open", "links": []})
    handler, _ = handler_of("stories raise-rating-review")
    handler(staff_of(admin=False), PERSON, day="2026-12-08", dryRun=True, inputFileText='{"suggestions": []}')
    assert seen == []
    answer = handler(staff_of(admin=False, client=SiteClient("erin")), PERSON, day="2026-12-08", inputFileText='{"suggestions": []}')
    assert [entry[:2] for entry in seen] == [("erin", "2026-12-08")] and answer["exitCode"] == 0


def test_link_references_is_checked_before_it_writes_and_uses_the_provenance_the_hosted_call_declared(monkeypatch):
    from .. import items_commands, story_reporting

    monkeypatch.setattr(story_reporting, "latest_story_version", lambda client, story: {"id": story})
    monkeypatch.setattr(story_reporting, "current_reference", lambda client, reference: {"lineageId": reference})
    monkeypatch.setattr(story_reporting, "story_references", lambda client, story: [])
    written = []
    monkeypatch.setattr(items_commands, "link_reference_to_story", lambda client, story, reference, **fields: written.append((client.name, story, reference, fields["role"])))
    handler, _ = handler_of("stories link-references")
    pairs = json.dumps([{"story": "s1", "reference": "r1", "role": "cited"}])
    monkeypatch.delenv("PAPYRUS_PROVENANCE", raising=False)
    with editing_as({"actorKind": "person"}):
        dry = handler(staff_of(admin=True), PERSON, body=pairs, dryRun=True)
        assert written == [] and "would be written (dry run)" in dry["text"]
        done = handler(staff_of(admin=True, client=SiteClient("dana")), PERSON, body=pairs)
    assert written == [("dana", "s1", "r1", "cited")] and "1 written" in done["text"]


def test_the_ledger_file_keeps_only_the_three_verbs_that_could_not_move():
    from .. import parity_ledger

    entries = json.loads((parity_ledger.LEDGER_DIRECTORY / "A08.json").read_text(encoding="utf-8"))["verbs"]
    assert set(entries) == set(LEFT_IN_THE_LEDGER)


def test_on_the_command_line_a_body_file_is_read_by_the_command_line_and_measured_as_the_function_always_did(monkeypatch, tmp_path):
    monkeypatch.setenv("PAPYRUS_PROVENANCE", json.dumps({"actorKind": "agent", "executionMode": "autonomous", "agentVendor": "V", "agentProduct": "P", "modelName": "M",
                                                         "modelVersionStatus": "unavailable"}))
    monkeypatch.chdir(tmp_path)
    (tmp_path / "draft.md").write_text("One sentence here. Another one follows.", encoding="utf-8")
    monkeypatch.setattr(grammar_cli, "cli_runnable", lambda verb: True)
    monkeypatch.setattr(grammar_cli, "_site_for", lambda verb, site: None)
    monkeypatch.setattr(grammar_cli, "_principal", lambda verb, choice, arguments: PERSON)
    monkeypatch.setattr(grammar_cli, "_signed_in_admin", lambda client: False)
    out = io.StringIO()
    assert grammar_cli.run(["stories", "measure-text", "--language", "en", "--body-file", "draft.md"], client=SiteClient("alice"), out=out) == 0
    assert out.getvalue().startswith("stories\tmeasure\tdraft\ten\tsize\tunit=word\tunits=6")
