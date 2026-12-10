"""Steps for features_backend/stories/story-rated.feature that read `stories procedure show` output."""
from behave import then


@then('the procedure output suggests a command for "{key}"')
def output_suggests(context, key):
    assert any(line.split("\t")[:2] == ["suggest", key] for line in context.output.splitlines()), context.output


@then('the procedure output suggests no command for "{key}"')
def output_suggests_none(context, key):
    assert not any(line.split("\t")[:2] == ["suggest", key] for line in context.output.splitlines()), context.output


@then("the procedure output says no step is next")
def output_nothing_next(context):
    assert any(line.startswith("next\tnothing") for line in context.output.splitlines()), context.output
