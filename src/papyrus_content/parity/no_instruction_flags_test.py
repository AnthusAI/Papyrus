"""A dry run or a check writes nothing, so an agent runs it as an admin without quoting an instruction; the real write still needs the quote."""
import pytest

from .. import wake_guard_check
from ..command_registry import BY_PATH, PARITY
from ..command_runner import InvalidArgument, Principal, StaffReads, ToolForbidden, run_command
from . import B02
from .B02_hosted_test import FakeChecker, connect, register  # noqa: F401 - connect is a fixture
from .B02_test import ADMIN_AGENT, ADMIN_PERSON, INSTRUCTION, SiteThatLetsOnlyAdminsTouchProcedures, run, seeded_site, signed_in_with_poisoned_aws  # noqa: F401 - the fixture applies here
from .roles import ADMIN, ParityDeclaration, enforce_role_gate

EXPECTED_FLAGS = {
    "procedures seed-required": ("dryRun", "check"),
    "procedures check-wake-guard": ("dryRun",),
    "procedures register": ("dryRun",),
    "knowledge runs start": ("dryRun",),
    "system pages rerender": ("dryRun",),
    "system config set-publish-approval": ("dryRun",),
}
AGENT_OF_AN_ADMIN = Principal("staff", "agent-1", is_agent=True, delegated_by="ada@example.test")
DECLARATION = ParityDeclaration(least_role=ADMIN, no_instruction_flags=("dryRun", "check"))


class AdminStaff:
    site_admin = True
    client = object()


def gate(arguments, declaration=DECLARATION, principal=AGENT_OF_AN_ADMIN):
    return enforce_role_gate(principal, AdminStaff(), declaration, arguments, words="x y", writes=True)


def test_each_verb_with_a_no_write_path_declares_the_flags_that_select_it():
    declared = {words: declaration.no_instruction_flags for words, declaration in PARITY.declarations.items() if declaration.no_instruction_flags}
    assert declared == EXPECTED_FLAGS
    for words, flags in declared.items():
        command = BY_PATH[tuple(words.split())].command
        assert all(flag in {**command.required, **command.optional} for flag in flags)
        assert command.writes == "writes" and PARITY.declarations[words].least_role == ADMIN


def test_an_agent_admin_write_without_a_quote_is_refused():
    with pytest.raises(InvalidArgument, match="on-instruction-of"):
        gate({})


@pytest.mark.parametrize("arguments", [{"dryRun": True}, {"check": True}])
def test_an_agent_admin_call_that_says_dry_run_or_check_needs_no_quote(arguments):
    assert gate(arguments) == "admin"


@pytest.mark.parametrize("arguments", [{"dryRun": False}, {"dryRun": "true"}, {"dryRun": None}, {"other": True}])
def test_only_a_true_flag_the_verb_declared_lifts_the_quote(arguments):
    with pytest.raises(InvalidArgument):
        gate(arguments)


def test_a_verb_that_declares_no_flags_always_needs_the_quote():
    with pytest.raises(InvalidArgument):
        gate({"dryRun": True}, ParityDeclaration(least_role=ADMIN))


def test_the_exemption_never_opens_the_verb_to_an_editor():
    editor_agent = Principal("staff", "agent-2", is_agent=True, delegated_by="ed@example.test")

    class EditorStaff(AdminStaff):
        site_admin = False

    with pytest.raises(ToolForbidden, match="admin"):
        enforce_role_gate(editor_agent, EditorStaff(), DECLARATION, {"dryRun": True}, words="x y", writes=True)


class RecordingClient:
    endpoint = "https://api.example.test/graphql"
    tenant_id = None

    def __init__(self):
        self.calls = []

    def graphql(self, query, variables=None):
        self.calls.append(query)
        raise AssertionError("A dry run reached the site.")


def wake_guard_staff(client):
    staff = StaffReads(client)
    staff.site_admin = True
    return staff


def test_a_wake_guard_dry_run_by_an_agent_runs_without_a_quote_and_writes_nothing():
    client = RecordingClient()
    answer = run_command(AGENT_OF_AN_ADMIN, "procedures check-wake-guard", {"procedureKey": "digest", "dryRun": True}, staff=wake_guard_staff(client))
    assert "dry-run" in answer["text"] and client.calls == []


def test_a_wake_guard_real_run_by_an_agent_needs_the_quote_and_starts_nothing(monkeypatch):
    started = []
    monkeypatch.setattr(wake_guard_check, "check_wake_guard", lambda client, **fields: started.append(fields) or {"status": "proved", "wakeKey": "k", "runId": "r"})
    with pytest.raises(InvalidArgument, match="on-instruction-of"):
        run_command(AGENT_OF_AN_ADMIN, "procedures check-wake-guard", {"procedureKey": "digest"}, staff=wake_guard_staff(RecordingClient()))
    assert started == []
    run_command(AGENT_OF_AN_ADMIN, "procedures check-wake-guard", {"procedureKey": "digest", **INSTRUCTION}, staff=wake_guard_staff(RecordingClient()))
    assert started[0]["apply"] is True


@pytest.mark.parametrize("flag", ["dryRun", "check"])
def test_seed_required_by_an_agent_without_a_quote_reads_and_writes_nothing(flag):
    site = seeded_site()
    writes_before = site.writes
    answer = run(B02.SEED_REQUIRED_WORDS, ADMIN_AGENT, site, json=True, **{flag: True})
    assert answer["exitCode"] == 0 and answer["json"]["action"] == ("check" if flag == "check" else "dry-run")
    assert site.writes == writes_before


def test_seed_required_by_an_agent_without_a_quote_is_refused_for_the_real_write():
    site = SiteThatLetsOnlyAdminsTouchProcedures()
    with pytest.raises(InvalidArgument, match="on-instruction-of"):
        run(B02.SEED_REQUIRED_WORDS, ADMIN_AGENT, site)
    assert site.writes == 0


def test_register_by_an_agent_dry_run_needs_no_quote_and_writes_nothing(connect):
    connect(FakeChecker())
    site = SiteThatLetsOnlyAdminsTouchProcedures()
    register(ADMIN_AGENT, site, dryRun=True)
    assert site.writes == 0 and site.uploads == []
    with pytest.raises(InvalidArgument, match="on-instruction-of"):
        register(ADMIN_AGENT, site)
    assert site.writes == 0
