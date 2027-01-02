"""Steps for features_backend/announcements/announcement-guides-and-help.feature: the announcements guides and the Recipe line of the help, on the command line and on the hosted tools."""
from behave import then


def _printed(context) -> str:
    return context.grammar_cli.out


@then('the printed guide contains "{text}"')
def printed_guide_contains(context, text):
    assert text in _printed(context), f"{text!r} is not in the guide:\n{_printed(context)[:400]}"


@then('the printed help ends with the line "{line}"')
def printed_help_ends_with(context, line):
    assert _printed(context).rstrip().splitlines()[-1] == line, _printed(context)[-300:]


@then('the printed help does not mention "{text}"')
def printed_help_does_not_mention(context, text):
    assert _printed(context).strip() and text not in _printed(context), _printed(context)[-300:]


@then('the tool answer lists the guide topics "{first}" and "{second}"')
def tool_lists_guides(context, first, second):
    names = {topic["name"] for topic in context.answer["result"]["topics"]}
    assert {first, second} <= names, names


@then('the tool answer\'s guide text contains "{text}"')
def tool_guide_contains(context, text):
    assert text in context.answer["result"]["text"], context.answer["result"]["text"][:300]


@then('the tool answer\'s help text ends with the line "{line}"')
def tool_help_ends_with(context, line):
    assert context.answer["result"]["text"].rstrip().splitlines()[-1] == line, context.answer["result"]["text"][-300:]
