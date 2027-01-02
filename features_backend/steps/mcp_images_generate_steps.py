"""Steps for features_backend/mcp/mcp-images-generate.feature: the tools function's handler with an in-memory store, a recording wake queue and a fake provider (a fake HTTP post)."""
from __future__ import annotations

import base64
import importlib.util
import json
import os
import shlex
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from behave import given, then, when

from features_backend.fixtures.tool_session import connection_arguments
from papyrus_content import agent_wakes
from papyrus_content.command_runner import StaffReads
from papyrus_content import spend_ledger
from papyrus_content.agent_policy import PolicyState
from papyrus_content.images import round_wake
from papyrus_content.images.round_budget import RoundBudget
from papyrus_content.monitor_stories_spend import SitePolicy
from papyrus_content.spend_ledger_test import FakeLedgerTable
from papyrus_content.images.candidates import InMemoryCandidateStore
from papyrus_content.images.profile_fakes import FakeBackend, profile_copy
from papyrus_content.images.providers import tiny_png

ENVIRONMENT = ("PAPYRUS_GRAPHQL_ENDPOINT", "PAPYRUS_TENANT_ID", "PAPYRUS_SINGLE_PUBLICATION_BACKEND", "PAPYRUS_SITE_HOST", "PAPYRUS_IMAGE_ROUNDS_ENABLED",
               "PAPYRUS_AGENT_PUBLICATION_ID", "PAPYRUS_IMAGE_KEY_PARAMETERS", "PAPYRUS_OPENAI_KEY_PARAMETER")
MODEL = "gpt-image-2.5-flare"
KEY_PARAMETER = "/amplify/shared/app/OPENAI_API_KEY"


class Killed(BaseException):
    """The runner's process ended in the middle of a provider call: nothing in the code can catch this."""


class Backend(FakeBackend):
    endpoint = "https://abc123.appsync-api.us-east-1.amazonaws.com/graphql"


def _handler():
    path = Path(__file__).resolve().parents[2] / "amplify/functions/mcp-tools/handler.py"
    spec = importlib.util.spec_from_file_location("papyrus_mcp_handler_images_generate", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def site(context, *, wired=True, provider="openai", model=MODEL, models=True, approved=True, ceiling=None):
    saved = {key: os.environ.get(key) for key in ENVIRONMENT}
    context.add_cleanup(lambda: [os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v) for k, v in saved.items()])
    for key in ENVIRONMENT:
        os.environ.pop(key, None)
    os.environ.update({"PAPYRUS_GRAPHQL_ENDPOINT": Backend.endpoint, "PAPYRUS_SITE_HOST": "news.example"})
    if wired:
        os.environ.update({"PAPYRUS_IMAGE_ROUNDS_ENABLED": "true", "PAPYRUS_AGENT_PUBLICATION_ID": "news", "PAPYRUS_IMAGE_KEY_PARAMETERS": json.dumps({"openai": KEY_PARAMETER})})
    document = profile_copy()
    document["generation"] = {**({"models": [{"provider": provider, "name": model, "quality": "low"}]} if models else {}), "spendApproved": approved,
                              **({"perDayCeilingUsd": ceiling} if ceiling is not None else {})}
    context.backend, context.store, context.wakes, context.posts, context.refuse_queue, context.provider_status, context.killed = Backend("ours", profile=document), InMemoryCandidateStore(), [], [], False, 200, False
    context.handler = _handler()
    context.handler.UserPoolClient = lambda endpoint, token, tenant: context.backend

    def wake_sender(sqs=None):
        def send(request, deduplication=None):
            if context.refuse_queue:
                raise RuntimeError("the queue is not reachable")
            context.wakes.append(request)
        return send

    for target, name, value in ((StaffReads, "document_files", context.backend.document_files), (StaffReads, "image_store_factory", staticmethod(lambda client: context.store)),
                                (agent_wakes, "wake_sender", wake_sender)):
        started = patch.object(target, name, value)
        started.start()
        context.add_cleanup(started.stop)


def fake_post(context):
    def post(url, headers, body):
        context.posts.append({"url": url, "headers": headers, "body": body})
        if context.killed_next:
            context.killed_next = False
            raise Killed()
        if context.provider_status != 200:
            return context.provider_status, {}, {"error": {"message": "The provider failed."}}
        return 200, {}, {"id": f"img-{len(context.posts)}", "data": [{"b64_json": base64.b64encode(tiny_png()).decode()}], "usage": {"input_tokens": 40, "output_tokens": 1000}}
    return post


def ask(context, command, tool="papyrus_write"):
    principal = {"kind": "staff", "subject": "an-agent", "idToken": "token"}
    context.result = context.handler.handler({"operation": "call", "principal": principal, "name": tool, "arguments": connection_arguments({"command": command})}, None)
    context.answer = context.result["structuredContent"]
    return context.answer


@given('a site whose tools hand image rounds to the runner and approve spending on "{model}"')
def wired_approved(context, model):
    site(context)
    context.killed_next = False


@given('a site whose tools hand image rounds to the runner but do not approve spending on "{model}"')
def wired_not_approved(context, model):
    site(context, approved=False)


@given("a site whose tools hand image rounds to the runner and have no approved image model")
def wired_no_model(context):
    site(context, models=False)


@given('a site whose tools hand image rounds to the runner and approve spending on "{model}" with a daily ceiling of {ceiling:f} dollars')
def wired_ceiling(context, model, ceiling):
    site(context, ceiling=ceiling)


@given('a site whose tools hand image rounds to the runner and approve spending on a "{provider}" model "{model}"')
def wired_other_provider(context, provider, model):
    site(context, provider=provider, model=model)


@given("a site whose tools are not wired for image rounds")
def not_wired(context):
    site(context, wired=False)


@given("{amount:f} dollars were already spent today")
def already_spent(context, amount):
    context.store.save_candidate({"id": "earlier", "roundId": "earlier-round", "position": 0, "status": "ready", "costUsd": amount, "createdAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")})


@given("the site's AI budget is {amount:d} dollars a month and {spent} dollars of it are spent")
def ai_budget(context, amount, spent):
    moment = datetime.now(timezone.utc)
    context.spend_table = FakeLedgerTable()
    spend_ledger.record_run(context.spend_table, tenant_id="ours", responsibility=None, run_id="earlier", period="month", cost_usd=spent, calls=1, unpriced_calls=0, moment=moment)
    site_policy = SitePolicy("ours", PolicyState(1, {"site": {"budget": {"amountUsd": amount, "period": "month"}}, "agents": {}}))
    context.round_budget = RoundBudget(context.spend_table, context.backend, site=lambda: site_policy, clock=lambda: moment)


@then("no provider was asked for a picture")
def nobody_asked(context):
    assert context.posts == [], context.posts


@then('every picture of the round failed with "{code}", saying "{one}" and "{other}"')
def every_picture_failed(context, code, one, other):
    rows = context.store.candidates_of(context.answers[-1]["result"]["roundId"])
    assert rows and all(row["status"] == "failed" and row["error"]["code"] == code and one in row["error"]["message"] and other in row["error"]["message"] for row in rows), rows


@then("the site's AI budget shows {amount} dollars spent and nothing set aside")
def budget_shows(context, amount):
    held = spend_ledger.spent(context.spend_table, tenant_id="ours", scope="ai", period="month", moment=datetime.now(timezone.utc))
    assert str(held.usd) == amount and held.reservedMicroUsd == 0, held


@given("the provider answers 500")
def provider_500(context):
    context.provider_status = 500


@given("the site's wake queue refuses messages")
def queue_refuses(context):
    context.refuse_queue = True


def generate(context, brief, *, count=None, use="cover", image_type="cover-illustration", request=None):
    command = f"images generate --use {use} --brief {shlex.quote(brief)}" + (f" --image-type {image_type}" if image_type else "") + (f" --count {count}" if count else "") \
              + (f" --request-id {request}" if request else "")
    context.answers = getattr(context, "answers", []) + [ask(context, command)]


@when('the agent asks to generate a cover picture with the brief "{brief}"')
def generate_cover(context, brief):
    generate(context, brief)


@when('the agent asks, as request "{request}", to generate a cover picture with the brief "{brief}"')
def generate_cover_as(context, request, brief):
    generate(context, brief, request=request)


@when('the agent asks to generate {count:d} cover pictures with the brief "{brief}"')
def generate_several(context, count, brief):
    generate(context, brief, count=count)


@when("the agent asks to generate an inline picture with no image type")
def generate_inline_untyped(context):
    generate(context, "A table", use="inline", image_type=None)


def run_runner(context):
    request = context.wakes[-1]
    context.runner_result = round_wake.make_the_round(request[round_wake.IMAGE_ROUND]["roundId"], request[round_wake.IMAGE_ROUND]["provider"], client=context.backend,
                                                      api_key=lambda: "test-key-not-used-for-anything", seconds_available=840, make_store=lambda client: context.store,
                                                      sleep=lambda seconds: None, post=fake_post(context), budget=getattr(context, "round_budget", None))


@when("the site's runner picks up the wake")
@when("the queue delivers the wake a second time")
def runner_runs(context):
    run_runner(context)


@when("the site's runner dies while the first picture is being made")
def runner_dies(context):
    context.killed_next = True
    try:
        run_runner(context)
    except Killed:
        pass
    else:
        raise AssertionError("the runner was meant to die")


@when("the round has waited longer than the queue keeps a wake")
def round_is_old(context):
    for row in context.store.candidates_of(context.answers[-1]["result"]["roundId"]):
        context.store.save_candidate({**row, "createdAt": "2026-01-01T00:00:00Z"})


def listed(context) -> dict:
    answer = ask(context, f"images candidates list {context.answers[-1]['result']['roundId']}", "papyrus")
    assert "result" in answer, answer
    return answer["result"]


@then('the answer gives a round id and its one picture is "{status}"')
def gives_round(context, status):
    result = context.answers[-1]["result"]
    assert result["roundId"] and [row["status"] for row in result["candidates"]] == [status], context.answers[-1]


@then("one wake for that round is on the site's queue and the provider was not called")
def one_wake(context):
    rounds = {wake[round_wake.IMAGE_ROUND]["roundId"] for wake in context.wakes}
    assert len(context.wakes) == 1 and rounds == {context.answers[-1]["result"]["roundId"]} and context.posts == [], (context.wakes, context.posts)


@then('the wake names the parameter that holds the "{provider}" key and not the key')
def names_parameter(context, provider):
    wake = context.wakes[0]
    assert wake["providerKeyParameter"] == KEY_PARAMETER and wake[round_wake.IMAGE_ROUND]["provider"] == provider and "test-key" not in json.dumps(wake), wake
    assert agent_wakes.wake_of(wake)["subject"] == wake[round_wake.IMAGE_ROUND]["roundId"]


@then('the agent listing the round sees its picture "{status}" and the round done')
def sees_picture(context, status):
    result = listed(context)
    assert [row["status"] for row in result["candidates"]] == [status] and result["done"] is True, result


@then('the agent listing the round sees its picture failed with the error "{code}" and the round done')
def sees_failed(context, code):
    result = listed(context)
    assert [row["status"] for row in result["candidates"]] == ["failed"] and result["done"] is True and result["candidates"][0]["error"]["code"] == code, result


@then('the agent listing the round sees picture 1 "{first}" with the error "{code}" and picture 2 "{second}"')
def sees_two(context, first, code, second):
    result = listed(context)
    one, two = result["candidates"]
    assert one["status"] == first and one["error"]["code"] == code and two["status"] == second and result["done"] is True, result


@then("the picture's cost is recorded from the tokens the provider reported and is in the day's spend")
def cost_recorded(context):
    round_id = context.answers[-1]["result"]["roundId"]
    candidate = context.store.candidates_of(round_id)[0]
    assert candidate["costUsd"] > 0 and candidate["usage"] == {"inputTokens": 40, "outputTokens": 1000}, candidate
    assert context.store.spent_on(datetime.now(timezone.utc).strftime("%Y-%m-%d")) == candidate["costUsd"]


@then('the agent is refused with "{code}" because "{reason}"')
def refused_because(context, code, reason):
    error = context.answers[-1]["error"]
    assert error["code"] == code and reason in json.dumps(error), error


@then('the agent is refused with "{code}"')
def refused(context, code):
    assert context.answers[-1]["error"]["code"] == code, context.answers[-1]


@then("nothing was recorded and no wake was sent")
def nothing_recorded(context):
    assert not context.store.rounds and set(context.store.candidates) <= {"earlier"} and context.wakes == [] and context.posts == [], (context.store.rounds, context.wakes)


@then("both answers give the same round id")
def same_round(context):
    assert len({answer["result"]["roundId"] for answer in context.answers}) == 1, context.answers
    assert len(context.store.rounds) == 1


@then("the provider was called {times:d} times in all")
def called_times(context, times):
    assert len(context.posts) == times, context.posts


@then('the only round recorded has its picture "{status}" with the error "{code}"')
def only_round(context, status, code):
    assert len(context.store.rounds) == 1
    rows = list(context.store.candidates.values())
    assert [row["status"] for row in rows] == [status] and rows[0]["error"]["code"] == code, rows
