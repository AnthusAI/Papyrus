import sys
import types

import pytest

from ..command_registry import BY_PATH, GRAMMAR
from ..command_runner import InvalidArgument, Principal, StaffReads, ToolForbidden, run_command
from . import A07
from .audit import audit_captured
from .roles import ADMIN

PERSON = Principal("staff", "ada@example.test")
AGENT = Principal("staff", "agent-7", is_agent=True, delegated_by="ada@example.test")
INSTRUCTION = {"onInstructionOf": "Ada", "quote": "load the seed"}
SECTIONS_SEED = """schemaVersion: 1
sections:
  - id: news
    title: News
    shortTitle: News
    type: canonical
    editorialMission: Report what happened.
    editorialPolicy: Lead with facts.
    enabled: true
    sortOrder: 1
"""
DOCTRINE_SEED = """schemaVersion: 1
doctrine:
  - kind: mission
    body:
      - Serve readers.
  - kind: policy
    body:
      - Name sources.
"""
MISSION_MARKDOWN = "Serve the readers of one city.\n\nTell them what changed."


class FakeSite:
    """A site client that keeps rows in memory and refuses to reach anything else."""

    tenant_id = None

    def __init__(self):
        self.rows = {}

    def list_by_index(self, index, value):
        return [row for row in self.rows.values() if row.get("slug") == value]

    def get_record(self, model, record_id):
        return self.rows.get((model, record_id))

    def create_record(self, model, record):
        self.rows[(model, record["id"])] = {**record, "_model": model}
        return record

    def update_record(self, model, record):
        self.rows[(model, record["id"])] = {**self.rows.get((model, record["id"]), {}), **record}
        return record

    def upsert(self, model, record):
        self.rows[(model, record["id"])] = {**record, "_model": model}
        return record


@pytest.fixture(autouse=True)
def amazon_calls_refused(monkeypatch):
    class Poisoned(types.ModuleType):
        def __getattr__(self, name):
            raise AssertionError("A07 verbs must not reach AWS.")

    monkeypatch.setitem(sys.modules, "boto3", Poisoned("boto3"))


def staff_of(site, *, admin=True, through=None):
    staff = StaffReads(client=site)
    staff.site_admin = admin
    staff.through = through
    return staff


def run(words, arguments, *, site, principal=PERSON, admin=True):
    return run_command(principal, " ".join(words.split()), arguments, staff=staff_of(site, admin=admin))


def test_the_three_verbs_are_registered_commands_declared_admin_only_with_a_seed_file_input():
    assert set(A07.MOVED) == {"knowledge sections import-from-file", "knowledge doctrine import-from-file", "knowledge doctrine update"}
    assert all(declaration.least_role == ADMIN for declaration in A07.MOVED.values())
    for words in A07.MOVED:
        verb = BY_PATH[tuple(words.split())]
        assert verb.route and not verb.cli_function
        assert sum(item.words == words for item in GRAMMAR) == 1


def test_importing_sections_creates_the_missing_ones_and_leaves_existing_ones_alone():
    site = FakeSite()
    answer = run("knowledge sections import-from-file", {"body": SECTIONS_SEED}, site=site)
    assert answer["exitCode"] == 0 and "create=1" in answer["text"]
    assert any(row["_model"] for row in site.rows.values())
    again = run("knowledge sections import-from-file", {"configText": SECTIONS_SEED}, site=site)
    assert "create=0" in again["text"] and "noop=1" in again["text"]


def test_importing_doctrine_creates_the_mission_and_policy_once():
    site = FakeSite()
    first = run("knowledge doctrine import-from-file", {"body": DOCTRINE_SEED}, site=site)
    second = run("knowledge doctrine import-from-file", {"body": DOCTRINE_SEED}, site=site)
    assert "create=2" in first["text"] and "create=0" in second["text"] and "noop=2" in second["text"]


def test_updating_the_doctrine_reports_a_dry_run_and_then_writes():
    site = FakeSite()
    dry = run("knowledge doctrine update", {"kind": "mission", "body": MISSION_MARKDOWN, "dryRun": True}, site=site)
    assert "dry run" in dry["text"] and not site.rows
    written = run("knowledge doctrine update", {"kind": "mission", "fileText": MISSION_MARKDOWN}, site=site)
    assert "saved" in written["text"] and len(site.rows) == 1


def test_a_hosted_call_must_send_the_text_of_its_seed_file():
    with pytest.raises(InvalidArgument, match="seed file"):
        run("knowledge sections import-from-file", {}, site=FakeSite())
    with pytest.raises(InvalidArgument, match="Missing the text"):
        run("knowledge doctrine import-from-file", {}, site=FakeSite())


@pytest.mark.parametrize("words,arguments", [("knowledge sections import-from-file", {"body": SECTIONS_SEED}),
                                             ("knowledge doctrine import-from-file", {"body": DOCTRINE_SEED}),
                                             ("knowledge doctrine update", {"kind": "mission", "body": MISSION_MARKDOWN})])
def test_an_editor_is_refused_with_one_plain_message_and_nothing_is_written(words, arguments):
    site = FakeSite()
    with pytest.raises(ToolForbidden, match="admin group"):
        run(words, arguments, site=site, admin=False)
    assert not site.rows


def test_an_agent_write_quotes_the_instruction_and_the_record_names_the_person_and_the_agent():
    site = FakeSite()
    with pytest.raises(InvalidArgument, match="on-instruction-of"):
        run("knowledge doctrine update", {"kind": "mission", "body": MISSION_MARKDOWN}, site=site, principal=AGENT)
    with audit_captured() as records:
        run("knowledge doctrine update", {"kind": "mission", "body": MISSION_MARKDOWN, **INSTRUCTION}, site=site, principal=AGENT)
    record = records[-1]
    assert record["words"] == "knowledge doctrine update" and record["outcome"] == "done"
    assert record["person"] == "ada@example.test" and record["agentSubject"] == "agent-7" and record["onInstructionOf"] == "Ada"


def test_the_flags_that_choose_a_site_are_refused_on_the_hosted_tools():
    with pytest.raises(InvalidArgument, match="not available on the hosted tools"):
        run("knowledge sections import-from-file", {"body": SECTIONS_SEED, "tenant": "other"}, site=FakeSite())
