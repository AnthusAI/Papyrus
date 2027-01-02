"""Steps for features_backend/agents/parity-a18.feature: the two moved assignment reads with fake clients. No network, login or AWS."""
import io
import json

from behave import given, then, when

from papyrus_content import grammar_cli, newsroom_context_pack, parity_ledger
from papyrus_content.command_registry import BY_PATH
from papyrus_content.command_runner import InvalidArgument, Principal, StaffReads, run_command
from papyrus_content.parity.audit import audit_captured

PERSON = Principal("staff", "ed@example.test")
AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ed@example.test")
ORPHAN_WORDS = ("assignments", "orphan-research-packets")
CONTEXT_PACK_WORDS = ("assignments", "context-pack")
PACKETS = [{"id": "packet-owned", "messageKind": "research_packet", "createdAt": "2026-12-01", "status": "done", "summary": "Owned"},
           {"id": "packet-orphan", "messageKind": "research_packet", "createdAt": "2026-12-02", "status": "done", "summary": "Orphan"}]
RELATIONS = [{"objectId": "packet-owned", "objectKind": "message", "subjectId": "assignment-1", "relationState": "current", "relationTypeKey": "produces"}]
ORPHAN_LINE = "2026-12-02\tpacket-orphan\tdone\tOrphan\n"


class FakeSiteClient:
    def __init__(self, name):
        self.name, self.tenant_id = name, None

    def list_records(self, model, *args, **kwargs):
        return {"Message": PACKETS, "SemanticRelation": RELATIONS}.get(model, [])

    def get_record(self, model, record_id):
        return None


@given("a site with two research packets of which one has no Assignment")
def step_site_with_packets(context):
    context.client = FakeSiteClient("alice")


@when("the A18 orphan research packets verb runs from the command line and from the tool")
def step_both_surfaces(context):
    verb = BY_PATH[ORPHAN_WORDS]
    context.tool_answer = run_command(PERSON, verb, {}, staff=StaffReads(client=context.client))["text"]
    patches = {"cli_runnable": lambda found: True, "_site_for": lambda found, site: None, "_principal": lambda found, choice, arguments: PERSON,
               "_signed_in_admin": lambda client: False}
    originals = {name: getattr(grammar_cli, name) for name in patches}
    for name, patch in patches.items():
        setattr(grammar_cli, name, patch)
    out = io.StringIO()
    try:
        context.cli_code = grammar_cli.run(list(ORPHAN_WORDS), client=context.client, out=out)
    finally:
        for name, original in originals.items():
            setattr(grammar_cli, name, original)
    context.cli_answer = out.getvalue()


@then("both answers list only the packet no Assignment owns")
def step_same_answers(context):
    assert context.cli_code == 0
    assert context.tool_answer == ORPHAN_LINE == context.cli_answer


@when("an agent working for a person runs the A18 orphan research packets verb")
def step_agent_runs(context):
    with audit_captured() as records:
        run_command(AGENT, BY_PATH[ORPHAN_WORDS], {}, staff=StaffReads(client=context.client))
    context.records = records


@then("the A18 audit record names the person and the agent")
def step_audit(context):
    (record,) = context.records
    assert record["person"] == "ed@example.test" and record["agentSubject"] == "agent-1" and record["actorKind"] == "agent" and record["outcome"] == "done"


@given("a site that builds a context pack")
def step_site_builds_pack(context):
    context.seen = {}

    def fake_pack(store, **fields):
        context.seen.update(client=store.name, **fields)
        return {"system": "role", "user": "story", "layers": [], "warnings": [], "contextHash": "h1", "editorialContextHash": "h2"}

    context.original_pack = newsroom_context_pack.build_context_pack
    newsroom_context_pack.build_context_pack = fake_pack
    context.add_cleanup(setattr, newsroom_context_pack, "build_context_pack", context.original_pack)
    context.client = FakeSiteClient("alice")


@when('an editor asks the tool for the context pack with the context profile "{profile}"')
def step_pack_with_context_profile(context, profile):
    answer = run_command(PERSON, BY_PATH[CONTEXT_PACK_WORDS], {"story": "story-1", "contextProfile": profile, "format": "json"}, staff=StaffReads(client=context.client))
    context.pack = json.loads(answer["text"])


@then('the pack is built for the profile "{profile}" with that editor\'s client')
def step_pack_built(context, profile):
    assert context.seen["profile"] == profile and context.seen["client"] == "alice" and context.pack["contextHash"] == "h1"


@then("a hosted call that gives the flag profile is refused")
def step_profile_refused(context):
    try:
        run_command(PERSON, BY_PATH[CONTEXT_PACK_WORDS], {"story": "story-1", "profile": "copywriter"}, staff=StaffReads(client=context.client))
    except InvalidArgument as refused:
        assert "--profile is not available" in str(refused)
    else:
        raise AssertionError("the flag profile was accepted on the hosted tools")


@then("the A18 ledger holds exactly the four verbs that were not moved")
def step_ledger(context):
    left = set(parity_ledger.load_ledger_files()["A18"]["verbs"])
    assert left == {"assignments story-cycle-output", "assignments build-assignment-agent-context", "assignments build-context", "assignments fact-check"}
