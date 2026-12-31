"""A signed-in editor's Delivery writes through the announcements write door (features_backend/announcements/announcements-withdraw-signed-in.feature).

The command runs the way ``papyrus --site ... announcements withdraw`` does: ``StaffReads.run_operation`` over the person's session client. That client reads the catalog but is refused
every Delivery write, as the site's API refuses a user-pool token; its ``graphql`` reaches the one service function's ``handle`` as the editor, which writes with its own role. No network, no AWS.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT, Path(__file__).resolve().parent):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from announcement_records_steps import delivery_row  # noqa: E402
from papyrus_content.announcements import deliveries, edit_handlers, handlers, list_handlers, review_handlers  # noqa: E402
from papyrus_content.announcements.records import BLOCKED, FAILED  # noqa: E402
from papyrus_content.image_service import handle  # noqa: E402
from papyrus_content.command_runner import StaffReads  # noqa: E402

EDITOR_GROUPS = ["editor"]


class SessionClient:
    """The person's own client: reads pass, a Delivery write is refused as the API refuses a user-pool token, and ``graphql`` is the door."""

    def __init__(self, context, who):
        self.context, self.who, self.refused, self.door_calls = context, who, [], 0
        self.tenant_id = None

    def __getattr__(self, name):
        return getattr(self.context.backend, name)

    def _write(self, model, record, name):
        if model == "Delivery":
            self.refused.append(record["id"])
            raise RuntimeError(f"GraphQL request failed: Not Authorized to access {name}Delivery on type Mutation")

    def update_record(self, model, record):
        self._write(model, record, "update")
        return self.context.backend.update_record(model, record)

    def update_record_if(self, model, record, condition):
        self._write(model, record, "update")
        return self.context.backend.update_record_if(model, record, condition)

    def create_record(self, model, record):
        self._write(model, record, "create")
        return self.context.backend.create_record(model, record)

    def graphql(self, query, variables=None):
        self.door_calls += 1
        identity = {"claims": {"name": self.who}, "groups": EDITOR_GROUPS, "username": self.who}
        envelope = handle({"fieldName": "announcementsWrite", "identity": identity, "arguments": variables}, env={"SITE_ORIGIN": "https://machines.example"},
                          client_factory=lambda: self.context.backend, files_factory=lambda client: None, delivery_files_factory=lambda client: self.context.files)
        return {"announcementsWrite": json.dumps(envelope)}


def _run(context, who, operation, arguments, *, iam=False):
    import os

    from papyrus_content import actor_identity

    for module in (edit_handlers, list_handlers, review_handlers, handlers):
        module._publication = lambda client: "publication"   # the publication's key is read from the site's own record, which these specs do not build
    context.add_cleanup(lambda value=os.environ.get("PAPYRUS_GRAPHQL_AUTH"): os.environ.__setitem__("PAPYRUS_GRAPHQL_AUTH", value) if value is not None else os.environ.pop("PAPYRUS_GRAPHQL_AUTH", None))
    os.environ.pop("PAPYRUS_GRAPHQL_AUTH", None)
    if iam:
        os.environ["PAPYRUS_GRAPHQL_AUTH"] = "iam"
    original = actor_identity.actor_kind
    actor_identity.actor_kind = lambda: "person"
    context.add_cleanup(lambda: setattr(actor_identity, "actor_kind", original))
    context.session = SessionClient(context, who)
    client = context.backend if iam else context.session
    context.command_error = None
    try:
        context.command_answer = StaffReads(client).run_operation(SimpleNamespace(is_agent=False, subject=who, is_operator=False), operation, arguments)
    except Exception as refused:   # the command's refusal carries the operation's code
        context.command_error = refused


def _delivery(context, channel, account):
    return delivery_row(context, channel, account)


@given('the Delivery "{channel:Q}" "{account:Q}" is blocked because the check of its link failed')
def blocked_for_link(context, channel, account):
    row = _delivery(context, channel, account)
    deliveries.Deliveries(context.backend, context.files).block_draft(row, by="link check", note="the link of the post answered HTTP 404")
    assert _delivery(context, channel, account)["state"] == BLOCKED


@given('the Delivery "{channel:Q}" "{account:Q}" failed to send')
def failed_to_send(context, channel, account):
    row = _delivery(context, channel, account)
    context.backend.records["Delivery"][row["id"]]["state"] = FAILED


@when('the signed-in editor "{who:Q}" withdraws the Delivery "{channel:Q}" "{account:Q}" with the papyrus command')
def editor_withdraws(context, who, channel, account):
    _run(context, who, "announcements_withdraw", {"delivery": _delivery(context, channel, account)["id"]})


@when('the signed-in editor "{who:Q}" retries the Delivery "{channel:Q}" "{account:Q}" with the papyrus command')
def editor_retries(context, who, channel, account):
    _run(context, who, "announcements_retry", {"delivery": _delivery(context, channel, account)["id"]})


@when('the signed-in editor "{who:Q}" releases the Delivery "{channel:Q}" "{account:Q}" with the papyrus command')
def editor_releases(context, who, channel, account):
    _run(context, who, "announcements_release", {"delivery": _delivery(context, channel, account)["id"]})


@then('the command answered with the Delivery withdrawn by "{who:Q}"')
def answered_withdrawn(context, who):
    answer = context.command_answer
    assert answer["state"] == "withdrawn" and answer["withdrawnBy"] == who, answer


@then('the Delivery "{channel:Q}" "{account:Q}" history says it was withdrawn by "{who:Q}"')
def history_withdrawn_by(context, channel, account, who):
    history = json.loads(_delivery(context, channel, account)["history"]) if isinstance(_delivery(context, channel, account)["history"], str) else _delivery(context, channel, account)["history"]
    assert history[-1]["by"] == who and history[-1]["state"] == "withdrawn", history


@then('the Delivery "{channel:Q}" "{account:Q}" history names "{who:Q}"')
def history_names(context, channel, account, who):
    row = _delivery(context, channel, account)
    history = json.loads(row["history"]) if isinstance(row["history"], str) else row["history"]
    assert any(line["by"] == who for line in history), history


@then("the editor's own credential wrote no Delivery")
def no_own_writes(context):
    assert context.session.refused == [] and context.session.door_calls == 1, (context.session.refused, context.session.door_calls)


def _door_judge(context):
    """The door's model: the fact check's fake judge and the Story's facts, in place of the function's model key (no model is called)."""
    from papyrus_content import fact_check, multi_search_research
    from datetime import datetime, timezone

    from papyrus_content.announcements import corrections, recheck_budget

    class BudgetWithRoom:
        def clock(self):
            return datetime(2026, 11, 17, 9, 0, tzinfo=timezone.utc)

        def set_aside(self, run_id):
            pass

        def count(self, run_id, *, model_call_made):
            pass

    for owner, name, value in ((multi_search_research, "openai_llm", lambda **options: None), (fact_check, "llm_judge", lambda llm=None, **options: context.correct_judge),
                               (corrections, "story_of", lambda client, announcement, **options: context.correct_story),
                               (recheck_budget, "budget_from_environment", lambda client, environment, **options: BudgetWithRoom())):
        original = getattr(owner, name)
        setattr(owner, name, value)
        context.add_cleanup(lambda owner=owner, name=name, original=original: setattr(owner, name, original))


@when('the signed-in editor "{who:Q}" corrects the Delivery "{channel:Q}" "{account:Q}" with the text "{text:Q}" with the papyrus command')
def editor_corrects(context, who, channel, account, text):
    _door_judge(context)
    _run(context, who, "announcements_correct", {"delivery": _delivery(context, channel, account)["id"], "text": text})


@when('the signed-in editor "{who:Q}" records the address "{url:Q}" for the Delivery "{channel:Q}" "{account:Q}" with the papyrus command')
def editor_records(context, who, url, channel, account):
    _run(context, who, "announcements_record_manual", {"delivery": _delivery(context, channel, account)["id"], "url": url})


@then('the correction was written as generation {generation:d} by "{who:Q}"')
def correction_written(context, generation, who):
    assert context.command_error is None, context.command_error
    assert context.command_answer["generation"] == generation, context.command_answer
    row = delivery_row(context, "x", "handle-1", generation)
    history = json.loads(row["history"]) if isinstance(row["history"], str) else row["history"]
    assert history[0]["by"] == who, history


@then('generation {generation:d} of "{channel:Q}" "{account:Q}" is under hard review and waits for approval')
def correction_waits_for_a_person(context, generation, channel, account):
    row = delivery_row(context, channel, account, generation)
    assert row["approval"] == "hard" and row.get("approvedVersion") is None, row
    assert row["state"] != "sent" and context.deliveries.get(row["id"])["approval"] == "hard"


@then('the correction was refused with "{code:Q}"')
def correction_refused(context, code):
    assert context.command_error is not None and getattr(context.command_error, "code", None) == code, (context.command_error, getattr(context.command_error, "code", None))
