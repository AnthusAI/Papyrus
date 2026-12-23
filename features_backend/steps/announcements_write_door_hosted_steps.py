import os

from behave import given, then, when

from papyrus_content.announcements import review_handlers


@given("a host running in the AWS lane")
def step_host(context):
    original = os.environ.get("PAPYRUS_GRAPHQL_AUTH")
    os.environ["PAPYRUS_GRAPHQL_AUTH"] = "iam"
    context.add_cleanup(lambda: os.environ.__setitem__("PAPYRUS_GRAPHQL_AUTH", original) if original is not None else os.environ.pop("PAPYRUS_GRAPHQL_AUTH", None))


@when("a call holding a person's own token releases a Delivery")
def step_release(context):
    context.through_door = review_handlers.uses_write_door("announcements_release", lambda: object(), review_handlers.PERSON_SESSION)


@when("a call holding a person's own token shows the announcement settings")
def step_settings(context):
    context.through_door = review_handlers.uses_write_door("announcements_settings_show", lambda: object(), review_handlers.PERSON_SESSION)


@then("the release goes through the write door")
def step_through(context):
    assert context.through_door is True


@then("the call does not go through the write door")
def step_not_through(context):
    assert context.through_door is False
