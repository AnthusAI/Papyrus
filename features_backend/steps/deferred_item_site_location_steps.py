"""A deferred monitor item is retried where the site is now (features_backend/agents/deferred-item-site-location.feature).

The setup and the runner's start are the steps of run-expiry.feature (run_expiry_steps.py), whose Background this feature shares."""
from __future__ import annotations

import sys
from pathlib import Path

from behave import given, then, when

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "procedures" / "newsroom" / "tests"))
import test_automation_gate as tag  # noqa: E402
from papyrus_content import automation_gate as ag  # noqa: E402

START = tag.NOW + 60   # the first sweep of the Background (run_expiry_steps.START)

LOCATION = ("tenantId", "siteBucket")


def rows(context):
    return context.table_.by_prefix("TRIGGER#")


def router_config(context):
    return context.table_.items[("MONITOR#ttab", ag.ROUTER_CONFIG_SK)]


def deferred(context):
    return ag.oldest_deferred(rows(context))


@given("the deferred rows were stored before the router config named the site's tenant and bucket")
def stored_before(context):
    waiting = [row for row in rows(context) if row["status"] == ag.STATUS_DEFERRED]
    assert len(waiting) == 2
    for row in waiting:
        for name in LOCATION:
            context.table_.items[(row["pk"], row["sk"])]["request"].pop(name, None)
        assert not any(name in context.table_.items[(row["pk"], row["sk"])]["request"] for name in LOCATION)
    assert all(router_config(context)["publications"][0].get(name) for name in LOCATION)


@given("the router config now names another bucket for the site")
def other_bucket(context):
    router_config(context)["publications"][0]["siteBucket"] = "distinctive-other-bucket"


@given("the router config no longer lists the publication")
def unlisted(context):
    router_config(context)["publications"] = []


@when("the router sweeps again after the slot freed")
def sweep_again(context):
    context.sent = []
    tag.sweep(context.table_, context.site, now=START + 120, started=context.sent)


def configured(context):
    publication = router_config(context)["publications"][0]
    return {name: publication[name] for name in LOCATION}


@then("one deferred ruling is started and it names the tenant and bucket of the router config")
def started_with_location(context):
    sent = [request for request in context.sent if not request.get("settle")]
    assert len(sent) == 1, context.sent
    assert {name: sent[0].get(name) for name in LOCATION} == configured(context), sent[0]


@then("the wake names the tenant and bucket of the router config")
def wake_with_location(context):
    (request,) = context.sent
    assert {name: request.get(name) for name in LOCATION} == configured(context), request


@then("the oldest deferred ruling still says deferred")
def still_deferred(context):
    assert len(deferred(context)) == 2
