"""Steps for features_backend/readers/parity-a11.feature: the A11 verbs through run_command with a fake proposal site. No network, login or AWS."""
import json

from behave import given, then, when

from papyrus_content.command_registry import BY_PATH
from papyrus_content.command_runner import InvalidArgument, Principal, StaffReads, ToolForbidden, run_command
from papyrus_content.parity.probe import Recorder, poisoned_world

EDITOR_PERSON = Principal("staff", "ed@example.test")
ADMIN_PERSON = Principal("staff", "ada@example.test")


def _row(identifier, state, *, title=None, body="Rename the topic."):
    return {"id": identifier, "kind": "rename", "title": title or f"Proposal {identifier}", "summary": None, "body": body, "targets": json.dumps([]), "evidence": None,
            "proposer": "ed@example.test", "state": state, "history": json.dumps([]), "communityResult": None, "pinned": False, "held": False, "override": None,
            "exclusions": json.dumps([]), "needsLook": None, "createdAt": "2026-10-01T00:00:00Z", "updatedAt": "2026-10-01T00:00:00Z"}


class _ProposalSite:
    tenant_id = None

    def __init__(self):
        self.rows = {"proposal-1": _row("proposal-1", "editor_review"), "proposal-2": _row("proposal-2", "draft")}
        self.sent = []

    def graphql(self, query, variables):
        self.sent.append(query)
        if "fileProposal(" in query:
            self.rows["proposal-new"] = _row("proposal-new", "draft", title=variables["title"], body=variables["body"])
            return {"fileProposal": {"status": "ok", "id": "proposal-new"}}
        if "transitionProposal(" in query:
            self.rows[variables["proposalId"]]["state"] = variables["state"]
            return {"transitionProposal": {"status": "ok", "id": variables["proposalId"]}}
        if "listProposals(" in query:
            return {"listProposals": {"items": [dict(row) for row in self.rows.values()], "nextToken": None}}
        raise AssertionError(f"Unexpected query {query}")


def _run(context, principal, words, *, admin, through=None, **arguments):
    staff = StaffReads(client=context.a11_site)
    staff.site_admin = admin
    if through:
        staff.through = through
    context.a11_refusal = None
    context.a11_recorder = Recorder()
    with poisoned_world(context.a11_recorder):
        try:
            return run_command(principal, BY_PATH[tuple(words.split())], arguments, staff=staff)
        except (ToolForbidden, InvalidArgument) as error:
            context.a11_refusal = str(error)


@given("an A11 site that holds a draft and a proposal in editor review")
def step_site(context):
    context.a11_site = _ProposalSite()


@when('an A11 editor runs "{words}" from the command line and from the hosted tools')
def step_both(context, words):
    context.a11_answers = [_run(context, EDITOR_PERSON, words, admin=False, through=through, json=True) for through in ("cli", None)]


@when('an A11 editor runs "{words}" for "{proposal}" from the hosted tools')
def step_editor(context, words, proposal):
    context.a11_answer = _run(context, EDITOR_PERSON, words, admin=False, proposal=proposal, **_arguments_of(words))


@when('an A11 admin runs "{words}" for "{proposal}" from the hosted tools')
def step_admin(context, words, proposal):
    context.a11_answer = _run(context, ADMIN_PERSON, words, admin=True, proposal=proposal, **_arguments_of(words))


def _arguments_of(words):
    return {"result": "declined", "reason": "Too broad"} if words == "readers override-proposal" else {}


@when('an A11 editor files a "{kind}" proposal titled "{title}" with the text "{text}" from the hosted tools')
def step_file(context, kind, title, text):
    context.a11_answer = _run(context, EDITOR_PERSON, "readers file-proposal", admin=False, kind=kind, title=title, body=text)


@then('both A11 answers are the same and name "{proposal}"')
def step_same(context, proposal):
    first, second = context.a11_answers
    assert first == second and proposal in first["text"], context.a11_answers


@then('the A11 proposal "{proposal}" is in the state "{state}"')
def step_state(context, proposal, state):
    assert context.a11_site.rows[proposal]["state"] == state, context.a11_site.rows[proposal]


@then("no A11 AWS call was made")
def step_no_aws(context):
    assert context.a11_recorder.aws_calls == []


@then('the A11 site holds a new draft proposal with the text "{text}"')
def step_new(context, text):
    assert context.a11_site.rows["proposal-new"]["body"] == text and context.a11_site.rows["proposal-new"]["state"] == "draft"


@then("the A11 call is refused as a verb for the admin group and nothing is sent to the site")
def step_refused(context):
    assert context.a11_refusal and "admin" in context.a11_refusal and context.a11_site.sent == []
