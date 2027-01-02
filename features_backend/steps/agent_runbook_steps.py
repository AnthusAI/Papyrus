"""The generated runbook and inventory (features_backend/agents/agent-runbook.feature). The definitions, the operation table and the runbook are the real code; the site's policy is a document."""
from __future__ import annotations

import copy
import sys
from pathlib import Path
from unittest import mock

from behave import given, then, when

REPO = Path(__file__).resolve().parents[2]
for entry in (REPO / "src", REPO):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content import agent_poke_in_handlers, agent_runbook  # noqa: E402
from papyrus_content.agent_definitions.definition import CORE_DIRECTORY, load_sets, resolve  # noqa: E402
from papyrus_content.agent_policy import PolicyState  # noqa: E402
from papyrus_content.images.handlers import Caller, ImageOperationError  # noqa: E402
from papyrus_content.images.operations import operation  # noqa: E402

PAGE = REPO / "docs" / "automated-processes.md"


def policy(**agents):
    return {"schemaVersion": 1, "site": {}, "agents": agents}


def by_id(context, agent):
    return next(item for item in context.definitions if item["id"] == agent)


@given("the core agent definitions")
def core(context):
    loaded = load_sets(CORE_DIRECTORY, CORE_DIRECTORY)
    assert not loaded.problems, loaded.problems
    context.definitions = copy.deepcopy(resolve(loaded))
    context.policy = policy()


@given('the site\'s policy puts the agent "{agent}" at the rung "{rung}"')
def at_rung(context, agent, rung):
    context.policy = policy(**{by_id(context, agent)["responsibility"]: {"rung": rung}})


@given('the site\'s policy keeps the agent "{agent}" at the rung "{rung}" but pauses it because "{why}"')
def paused(context, agent, rung, why):
    context.policy = policy(**{by_id(context, agent)["responsibility"]: {"rung": rung, "paused": True, "pausedReason": why}})


@given("the site's policy names no agents")
def none(context):
    context.policy = policy()


@when('the runbook of "{agent}" is made')
def make(context, agent):
    context.book = agent_runbook.runbook(by_id(context, agent), context.policy)
    context.books = [*getattr(context, "books", []), context.book]


@when('the runbook of "{agent}" is made again')
def make_again(context, agent):
    make(context, agent)


def sections(context):
    return {section["key"]: " ".join(section["lines"]) for section in context.book["sections"]}


@then('the runbook says "{words}"')
def says(context, words):
    assert words in context.book["text"], context.book["text"]


@then("the runbook marks each operation the agent uses as either done at this rung or asked of a person")
def marks(context):
    lines = [line for section in context.book["sections"] if section["key"] == "rung" for line in section["lines"] if line.startswith((agent_runbook.ALLOWED, agent_runbook.ASKS))]
    assert lines and any(line.startswith(agent_runbook.ASKS) for line in lines), lines
    assert len(lines) == len(by_id(context, context.book["agent"])["operations"])


@then("the runbook says that at observe it asks a person before it does what needs a higher rung")
def asks(context):
    assert "It asks a person before it does:" in sections(context)["asks"], sections(context)["asks"]


@then('the runbook starts with "{mark}" and says the site\'s policy does not name it')
def starts_unnamed(context, mark):
    first = context.book["sections"][1]["lines"][0]
    assert first.startswith(mark) and "does not name it" in first and context.book["running"] is False, first


@then('the runbook starts with "{mark}" and says "{why}"')
def starts_paused(context, mark, why):
    first = context.book["sections"][1]["lines"][0]
    assert first.startswith(mark) and why in first and context.book["paused"] is True and context.book["running"] is False, first


@then('the runbook\'s pause section names the command of the operation "{name}" with the agent "{agent}"')
def pause_command(context, name, agent):
    command = operation(name).command
    assert command in sections(context)["pause"] and f"{command} --agent {by_id(context, agent)['responsibility']}" in sections(context)["pause"], sections(context)["pause"]


@then('the runbook\'s undo section names the commands of the operations "{first}" and "{second}"')
def undo_commands(context, first, second):
    for name in (first, second):
        assert operation(name).command in sections(context)["undo"], sections(context)["undo"]


@then("the runbook's unknown section says the agent is safe to repeat")
def safe(context):
    assert "It is safe to repeat" in sections(context)["unknown"], sections(context)["unknown"]


@when('the definition of "{agent}" is changed so that it is not safe to repeat')
def not_safe(context, agent):
    by_id(context, agent)["safeToRepeat"] = False


@then("the runbook's unknown section says the agent is not safe to repeat and that the run is recorded as Outcome unknown")
def not_safe_says(context):
    assert "It is not safe to repeat" in sections(context)["unknown"] and "! Outcome unknown" in sections(context)["unknown"], sections(context)["unknown"]


@when('the definition of "{agent}" gains the must-never rule "{rule}"')
def gains(context, agent, rule):
    context.before_page = getattr(context, "before_page", None)
    by_id(context, agent)["template"]["mustNever"].append(rule)


@then('the second runbook names the rule "{rule}" and the first does not')
def second(context, rule):
    first, again = context.books
    assert rule not in first["text"] and rule in again["text"]


@then("every section of the runbook holds words")
def words(context):
    assert len(context.book["sections"]) == 8 and all(section["title"] and section["lines"] and all(line.strip() for line in section["lines"]) for section in context.book["sections"])


@then("the runbook names no source file or module")
def no_code(context):
    for marker in ("src/", "papyrus_content", ".py", "agent_policy/", "images/operations"):
        assert marker not in context.book["text"], marker


@then("every operation line starts with a mark and its words")
def operation_lines(context):
    lines = [line for section in context.book["sections"] if section["key"] == "rung" for line in section["lines"] if ": " in line and line.split(":")[0] in (agent_runbook.ALLOWED, agent_runbook.ASKS)
             or line.startswith((agent_runbook.ALLOWED, agent_runbook.ASKS))]
    assert lines and all(line.startswith(("✓ Does it", "? Asks a person")) for line in lines), lines


# --- the signed-in lane and the board ----------------------------------------------------------------------------------------------------

class Rows:
    tenant_id = "alpha"

    def __init__(self, definitions):
        self.rows = [{"id": item["id"], "definition": item} for item in definitions]

    def list_tenant_rows(self, model, fields):
        assert model == "Automation"
        return self.rows


class Store:
    def __init__(self, document):
        self.document = document

    def read(self, tenant_id):
        return PolicyState(3, self.document)


@given('a site whose registered agents are the core definitions and whose policy puts "{responsibility}" at the rung "{rung}"')
def site(context, responsibility, rung):
    context.policy = policy(**{responsibility: {"rung": rung}})
    context.client = Rows(context.definitions)


@when('an admin asks for the runbook of "{agent}"')
def ask(context, agent):
    context.refusal, context.answer = None, None
    with mock.patch("papyrus_content.agent_policy.AgentPolicyStore", lambda site_store: Store(context.policy)), mock.patch.object(agent_poke_in_handlers, "_site_store", lambda client: None):
        try:
            context.answer = agent_poke_in_handlers.show_runbook(context.client, {"id": agent}, Caller(kind="person", subject="ada", is_admin=True))
        except ImageOperationError as error:
            context.refusal = error


@then('the answer is the runbook of "{agent}" at the rung "{rung}" and lists the site\'s agents')
def answered(context, agent, rung):
    book = context.answer["runbook"]
    assert book["agent"] == agent and book["rung"] == rung and book == agent_runbook.runbook(by_id(context, agent), context.policy)
    assert sorted(item["id"] for item in context.answer["agents"]) == sorted(item["id"] for item in context.definitions if item["operations"])   # an agent with no operations (hygiene) has no rung to set and is no agent here


@then("the answer is refused with not_found and names the agents the site has")
def refused(context):
    assert context.refusal is not None and context.refusal.code == "not_found" and "rate" in context.refusal.message and "announce" in context.refusal.message, context.refusal


# --- the inventory ---------------------------------------------------------------------------------------------------------------------

@when("the inventory is made")
def inventory(context):
    context.inventory = agent_runbook.inventory(context.definitions)


@then("it lists every core agent with its 11 template lines")
def lists(context):
    for item in context.definitions:
        assert f"#### {item['id']}" in context.inventory
    for label in ("Trigger", "Inputs", "The decision", "May write", "Must never", "Seen and reversed", "Records", "Fails", "Cost and bound", "Measured", "Gherkin"):
        assert context.inventory.count(f"- **{label}.**") == len(context.definitions), label


@then("the page docs/automated-processes.md holds exactly that inventory")
def page_holds(context):
    assert agent_runbook.stale_in(PAGE.read_text(encoding="utf-8"), context.definitions) is None


@given("a copy of the page whose inventory block is edited by hand")
def edited_page(context):
    page = PAGE.read_text(encoding="utf-8")
    context.page = page.replace("#### announce", "#### announce (reworded by hand)", 1)
    assert context.page != page


@when("the guard checks the page against the definitions")
def guard(context):
    context.problem = agent_runbook.stale_in(context.page, context.definitions)


@when("the guard checks the page against the changed definitions")
def guard_changed(context):
    context.problem = agent_runbook.stale_in(PAGE.read_text(encoding="utf-8"), context.definitions)


@then("the guard says the inventory differs and names the command that rewrites it")
def guard_says(context):
    assert context.problem and "differs" in context.problem and "scripts/generate_agent_inventory.py" in context.problem, context.problem


# --- the hosted tools function -----------------------------------------------------------------------------------------------------------

@given('the hosted tools function of a site whose media bucket is "{bucket}"')
def hosted(context, bucket):
    context.hosted_bucket = bucket


@when("the hosted tools offer their commands")
def offered(context):
    from papyrus_content.hosted_commands import hosted_commands

    context.offered = hosted_commands({}, tenant=None, single_publication=True)


@then('they offer "{first}" and "{second}"')
def offers(context, first, second):
    assert first in context.offered and second in context.offered


@when('the agent policy is read for the site "{tenant}" from the hosted tools function')
def read_policy(context, tenant):
    import io
    import json
    import os

    from papyrus_content.agent_definitions.cli import _site_store_for

    class S3:
        def __init__(self):
            self.reads = []

        def get_object(self, Bucket, Key):
            self.reads.append((Bucket, Key))
            return {"Body": io.BytesIO(json.dumps({"schemaVersion": 1, "site": {}, "agents": {}}).encode())}

    class Catalogue:
        def __init__(self, client):
            pass

        def get(self, model, row_id):
            if model == "SiteDocument":
                return {"id": row_id, "tenantId": tenant, "kind": "agents", "currentVersion": 1, "s3Key": f"tenants/{tenant}/site/agents/1.json", "sha256": None}
            return {"id": row_id, "tenantId": tenant, "documentId": f"{tenant}#agents", "version": 1, "s3Key": f"tenants/{tenant}/site/agents/1.json", "sha256": None}

    context.s3 = S3()
    with mock.patch.dict(os.environ, {"PAPYRUS_SITE_BUCKET": context.hosted_bucket}), mock.patch("boto3.client", lambda name: context.s3), \
            mock.patch("papyrus_content.agent_policy.catalogue.SiteCatalogueTable", Catalogue):
        store = _site_store_for(object())
        context.bucket_used = store.bucket if hasattr(store, "bucket") else None
        try:
            from papyrus_content.agent_policy import AgentPolicyStore

            AgentPolicyStore(store).read(tenant)
        except Exception as error:   # the fake catalogue need not satisfy every check; what was read is what is asserted
            context.read_error = error


@then('the policy body is read from the bucket "{bucket}" by the function\'s own role')
def read_bucket(context, bucket):
    assert context.s3.reads and all(read[0] == bucket for read in context.s3.reads), (context.s3.reads, getattr(context, "read_error", None))


@then('the object read is under "{prefix}" and no other prefix')
def read_prefix(context, prefix):
    assert all(read[1].startswith(prefix) for read in context.s3.reads), context.s3.reads
