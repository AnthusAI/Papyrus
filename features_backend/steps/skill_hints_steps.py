"""Steps for features_backend/guidance/skill-hints.feature: skill hints from the skills' own front matter, and the checks on it."""
from __future__ import annotations

from behave import given, then, when

from features_backend.fixtures.tool_session import call_tool
from papyrus_content import command_runner
from papyrus_content.hints import Facts, select
from papyrus_content.hints.skill_hints import Trigger, packaged_triggers, skill_hints
from papyrus_content.hosted_commands import hosted_commands
from papyrus_content.skills import front_matter, supporting_file


def _hints(context):
    return context.envelope.get("hints", []) if hasattr(context, "envelope") else context.found


@given('the next step of the Story "{story}" is "{step}"')
def next_step_is(context, story, step):
    context.procedure = {"procedure": {"stage": "illustration", "next": {"key": step, "title": "Illustrate"}, "skipped": [], "steps": []}, "suggest": []}


@when('the answer to "stories procedure show {story}" is built')
def build_procedure(context, story):
    context.found = select(Facts("stories procedure show", {"lineageId": story}, result=context.procedure, surface="mcp", runnable=lambda verb: True))


@then('a hint of kind "skill" names the skill "{name}" with the command "{command}"')
def names_skill(context, name, command):
    found = [hint for hint in _hints(context) if hint["kind"] == "skill" and hint.get("skill") == name]
    assert found and found[0]["command"] == command, _hints(context)


@then("each skill hint's why is that skill's summary")
def why_is_summary(context):
    skills = [hint for hint in context.found if hint["kind"] == "skill"]
    assert skills and all(hint["why"] == front_matter(hint["skill"])["metadata"]["summary"] for hint in skills), skills


@given('the skill "{name}" maps "after: {words}" to the file "{path}"')
def maps_file(context, name, words, path):
    found = [trigger for trigger in packaged_triggers() if trigger.skill == name and trigger.kind == "after" and trigger.value == words]
    assert found and found[0].file == path, found
    context.skill_file = (name, path)


@when('the answer to "images candidates create" with an upload is built')
def build_candidate(context):
    result = {"ok": True, "op": "image_candidate_add", "result": {"candidate": {"id": "candidate-1"}}}
    context.found = select(Facts("images candidates create", {"story": "story-1", "imageType": "cover-photo", "upload": "picture-upload-1"}, result=result,
                                 surface="mcp", runnable=lambda verb: True))


@then('a hint of kind "skill" has the command "{command}"')
def skill_command(context, command):
    assert any(hint["kind"] == "skill" and hint["command"] == command for hint in _hints(context)), _hints(context)


@then("that file is in the skill's folder")
def file_in_folder(context):
    name, path = context.skill_file
    assert supporting_file(name, path) is not None


@then('no hint of kind "skill" names "{name}"')
def no_skill(context, name):
    assert not [hint for hint in _hints(context) if hint["kind"] == "skill" and hint.get("skill") == name], _hints(context)


@when('an agent asks the papyrus tool for "{command}"')
def ask_help(context, command):
    staff = command_runner.StaffReads(object())
    staff.available_commands = hosted_commands({}, tenant=None, single_publication=True)
    context.envelope = call_tool(command_runner.Principal("staff", "an-agent", is_agent=True), "papyrus", {"command": command}, staff=staff)


@then('the help ends with "{recipe}" and "{skill}"')
def help_ends(context, recipe, skill):
    lines = context.envelope["result"]["text"].rstrip().splitlines()
    assert lines[-2:] == [recipe, skill], lines[-3:]


@given('a skill whose audience is agent maps "after: {words}"')
def agent_skill(context, words):
    context.triggers = (Trigger("procedure-only", "agent", "For procedure agents.", "after", words),)
    context.words = words


@when("the answer to \"references approve\" is built for the papyrus_write tool")
def build_mcp(context):
    context.found = skill_hints(Facts(context.words, result={"ok": True}, surface="mcp", runnable=lambda verb: True), triggers=context.triggers)


@when("the same answer is built for the command line")
def build_cli(context):
    context.found = skill_hints(Facts(context.words, result={"ok": True}, surface="cli"), triggers=context.triggers)


@then("no hint names that skill")
def none_named(context):
    assert not [hint for hint in context.found if hint.get("skill") == "procedure-only"], context.found


@then("a hint names that skill")
def one_named(context):
    assert [hint for hint in context.found if hint.get("skill") == "procedure-only"], context.found


def _skill_text(summary: str, entries: str) -> str:
    when = "\n".join("    - " + "\n      ".join(part.strip() for part in entry.split(",")) for entry in [entries])
    return f"---\nname: sample-skill\ndescription: A sample.\nmetadata:\n  audience: editor\n  summary: {summary}\n  when:\n{when}\n---\n\n# A skill\n"


@given('a packaged skill\'s front matter has the summary "{summary}" and maps "{entry}"')
def front_matter_with(context, summary, entry):
    text = _skill_text(summary, entry)
    context.sample = ("skill", "sample-skill", "editor", text)
    context.sample_skill = ("sample-skill", "editor", text, entry)


@given("a packaged skill's summary is longer than 140 characters")
def long_summary(context):
    front_matter_with(context, "Covers " + "a very long and winding account of figures " * 4 + "end.", "group: figures")
