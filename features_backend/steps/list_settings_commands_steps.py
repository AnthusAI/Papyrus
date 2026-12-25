"""The list settings operations (features_backend/announcements/list-settings-commands.feature, PPY-d99539): the handlers of the operation table over an in-memory site store."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.agent_policy import AgentPolicyStore  # noqa: E402
from papyrus_content.agent_policy.function import handle  # noqa: E402
from papyrus_content.agent_policy.function_test import ENVIRONMENT, Bucket, Catalogue, event  # noqa: E402
from papyrus_content.announcements import list_settings_handlers as handlers  # noqa: E402
from papyrus_content.images.handlers import Caller, ImageOperationError  # noqa: E402
from papyrus_content.list_cadence.store import ListSettingsStore, RemoteListSettingsStore  # noqa: E402
from papyrus_content.site_store import SiteStore  # noqa: E402

PEOPLE = {"ryan": Caller(kind="person", subject="ryan", is_admin=True), "ellie": Caller(kind="person", subject="ellie"), "an agent": Caller(kind="agent", subject="bot")}


class Client:
    tenant_id = "alpha"


def daily(time="07:00", stars=3) -> dict:
    return {"name": "Daily summary", "cadence": "daily", "sendAt": {"time": time}, "timeZone": "America/New_York", "rule": {"sections": [], "types": ["article"], "tags": [], "minStars": stars},
            "workingDocument": "delivery", "template": "roundup", "agent": "assembler", "rung": "prepare"}


def run(context, function, arguments, who):
    context.error, context.answer = None, None
    try:
        context.answer = function(Client(), arguments, PEOPLE[who], context.store).result
    except ImageOperationError as error:
        context.error = error


@given("a site with no saved lists")
def site(context):
    context.hosted = handlers.hosted_publication
    handlers.hosted_publication = lambda client: {"key": "alpha"}
    context.add_cleanup(lambda: setattr(handlers, "hosted_publication", context.hosted))
    context.policy = AgentPolicyStore(SiteStore(Bucket(), "bucket", Catalogue()))
    context.store = ListSettingsStore(context.policy.site_store)
    context.error = context.answer = None


@when("an agent shows the lists")
def show_all(context):
    run(context, handlers.lists_show, {}, "an agent")


@when('an agent shows the list "{list_id}"')
def show_one(context, list_id):
    run(context, handlers.lists_show, {"list": list_id}, "an agent")


@when('the admin "{who}" sets the list "{list_id}" to a daily summary at 07:00 New York time because "{reason}"')
@given('the admin "{who}" set the list "{list_id}" to a daily summary at 07:00 New York time because "{reason}"')
def set_daily(context, who, list_id, reason):
    run(context, handlers.lists_update, {"list": list_id, "entry": daily(), "reason": reason}, who)
    assert context.error is None, context.error


@when('the editor "{who}" sets the list "{list_id}" to a daily summary at 07:00 New York time because "{reason}"')
def set_daily_editor(context, who, list_id, reason):
    run(context, handlers.lists_update, {"list": list_id, "entry": daily(), "reason": reason}, who)


@when('the admin "{who}" sets the list "{list_id}" with a minimum of {stars:d} stars because "{reason}"')
def set_low(context, who, list_id, stars, reason):
    run(context, handlers.lists_update, {"list": list_id, "entry": daily(stars=stars), "reason": reason}, who)


@when('an agent checks the list "{list_id}" with its send time moved to "{time}"')
def check_moved(context, list_id, time):
    run(context, handlers.lists_check, {"list": list_id, "entry": daily(time=time)}, "an agent")


@when('an agent checks the list "{list_id}" as it is')
def check_same(context, list_id):
    run(context, handlers.lists_check, {"list": list_id, "entry": daily()}, "an agent")


@when('an agent checks the list "{list_id}" with a minimum of {stars:d} stars')
def check_low(context, list_id, stars):
    run(context, handlers.lists_check, {"list": list_id, "entry": daily(stars=stars)}, "an agent")


@when('an agent removes the list "{list_id}" because "{reason}"')
def agent_removes(context, list_id, reason):
    run(context, handlers.lists_delete, {"list": list_id, "reason": reason}, "an agent")


@when('the admin "{who}" removes the list "{list_id}" because "{reason}"')
def admin_removes(context, who, list_id, reason):
    run(context, handlers.lists_delete, {"list": list_id, "reason": reason}, who)
    assert context.error is None, context.error


@when('an agent sets the list "{list_id}" to a daily summary at 07:00 New York time because "{reason}"')
def agent_sets(context, list_id, reason):
    run(context, handlers.lists_update, {"list": list_id, "entry": daily(), "reason": reason}, "an agent")


def _function(context, claims_client="console-client"):
    def send(request):
        return handle(event(request, client=claims_client), context.policy, ENVIRONMENT, "alpha")

    context.answered = []

    def recording(request):
        answer = send(request)
        context.answered.append(answer)
        return answer

    return RemoteListSettingsStore(context.policy.site_store, recording)


@when('the admin "{who}" sets the list "{list_id}" through the site\'s function to a daily summary at 07:00 New York time because "{reason}"')
def through_function(context, who, list_id, reason):
    context.store = _function(context)
    run(context, handlers.lists_update, {"list": list_id, "entry": daily(), "reason": reason}, who)
    assert context.error is None, context.error


@when('the admin "{who}" sets the list "{list_id}" through the site\'s function with a credential that is not a person\'s')
def through_function_other_credential(context, who, list_id):
    context.store = _function(context, claims_client="cli-client")
    run(context, handlers.lists_update, {"list": list_id, "entry": daily(), "reason": "x"}, who)
    assert context.error is None, context.error


@when('someone with no role sets the list "{list_id}" through the site\'s function')
def through_function_no_role(context, list_id):
    def send(request):
        answer = handle(event(request, groups=("reader",)), context.policy, ENVIRONMENT, "alpha")
        context.answered.append(answer)
        return answer

    context.answered = []
    context.store = RemoteListSettingsStore(context.policy.site_store, send)
    run(context, handlers.lists_update, {"list": list_id, "entry": daily(), "reason": "x"}, "ryan")


@given('the stored lists still carry the removed reviewed-only field on "{first}" and "{second}"')
def stored_with_removed_field(context, first, second):
    entry = {**daily(), "requireReviewedSource": True}
    context.policy.site_store.save("alpha", "lists", {"schemaVersion": 1, "lists": {first: entry, second: {**entry, "cadence": "weekly", "sendAt": {"day": "monday", "time": "04:00"}}}}, "someone", note="before")


@then('the tick that reads the lists refuses in words that they still carry "{words}"')
def tick_refuses(context, words):
    from papyrus_content.list_cadence.settings import ListSettingsError

    try:
        ListSettingsStore(context.policy.site_store).read("alpha")
    except ListSettingsError as error:
        assert words in error.message and "lists update" in error.message, error.message
    else:
        raise AssertionError("the lists were read in spite of the removed field")


@then('the answer says the lists "{first}" and "{second}" still carry "{field}" and shows them without it')
def answer_says_retired(context, first, second, field):
    assert context.error is None, context.error
    assert context.answer["retired"] == {field: [first, second]} and all(field not in entry for entry in context.answer["lists"].values()), context.answer


@then("no stored list carries the removed reviewed-only field")
def none_carry_it(context):
    state = ListSettingsStore(context.policy.site_store).read("alpha")
    assert state.document["lists"] and all("requireReviewedSource" not in entry for entry in state.document["lists"].values()), state.document


@then("the lists are at version {version:d} and there are none")
def none_at(context, version):
    assert context.error is None, context.error
    state = context.answer if context.answer is not None and "lists" in context.answer else {"version": context.store.read("alpha").version, "lists": context.store.read("alpha").document["lists"]}
    assert (state["version"], state["lists"]) == (version, {}), state


@then('the lists are at version {version:d} and name "{list_id}"')
def named_at(context, version, list_id):
    state = ListSettingsStore(context.policy.site_store).read("alpha")
    assert state.version == version and list(state.document["lists"]) == [list_id], state


@then("the lists are still at version {version:d}")
def still_at(context, version):
    assert ListSettingsStore(context.policy.site_store).read("alpha").version == version


@then('the list "{list_id}" is a daily list sent at "{time}" in "{zone}"')
def daily_at(context, list_id, time, zone):
    entry = ListSettingsStore(context.policy.site_store).read("alpha").document["lists"][list_id]
    assert (entry["cadence"], entry["sendAt"]["time"], entry["timeZone"]) == ("daily", time, zone), entry


@then('the answer holds only the list "{list_id}"')
def only(context, list_id):
    assert list(context.answer["lists"]) == [list_id], context.answer


@then('the check says the list would change and its "{field}" would go from "{before}" to "{after}"')
def would_change(context, field, before, after):
    assert context.answer["action"] == "change" and context.answer["changed"][field] == {"from": {"time": before}, "to": {"time": after}}, context.answer


@then("the check says nothing would change")
def unchanged(context):
    assert context.answer["unchanged"] is True and context.answer["changed"] == {}, context.answer


@then('the list command is refused saying "{words}"')
def refused_saying(context, words):
    assert context.error is not None and words in str(context.error), (context.error, context.answer)


@then('the list command is refused with the code "{code}"')
def refused_with(context, code):
    assert context.error is not None and context.error.code == code, (context.error, context.answer)


@then('the function answers the lists change with "{code}"')
def function_answers(context, code):
    assert context.answered and context.answered[-1].get("error") == code, context.answered


@then("the command line and the hosted tools serve every list settings operation")
def served_by_the_command_runner(context):
    from papyrus_content.command_runner import StaffReads

    served = StaffReads(Client())._operation_handlers()   # the real merge, not a stand-in: the command line answered "not built yet" when this module was left out of it
    missing = [name for name in handlers.LIST_SETTINGS_HANDLERS if name not in served]
    assert not missing, missing


@when("the site's deploy asks the function to remove the retired list fields")
@when("the site's deploy asks the function to remove the retired list fields again")
def deploy_asks(context):
    from papyrus_content.agent_policy.function import handle_deploy_migration
    from papyrus_content.list_cadence.store import DEPLOY_MIGRATION

    context.versions_before = context.policy.site_store.current_version("alpha", "lists")
    context.migration = handle_deploy_migration({"deployMigration": DEPLOY_MIGRATION, "tenantId": "alpha"}, context.policy, "alpha")


@then('the function says the retired list fields were "{summary}" on "{first}" and "{second}"')
def migration_removed(context, summary, first, second):
    assert context.migration["ok"] and context.migration["listRetired"] == summary and context.migration["removed"] == {"requireReviewedSource": [first, second]}, context.migration


@then('the function says the retired list fields are "{summary}" and nothing was written')
def migration_none(context, summary):
    assert context.migration["listRetired"] == summary and context.policy.site_store.current_version("alpha", "lists") == context.versions_before, context.migration
