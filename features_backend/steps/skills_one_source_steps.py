"""Steps for features_backend/mcp/skills-one-source.feature. The connection is that of mcp-unified-tools.feature."""
import io
import os
import re
import shlex
from pathlib import Path
from unittest.mock import patch

from behave import given, then, when

from features_backend.fixtures.tool_session import connection_arguments

REPO_ROOT = Path(__file__).resolve().parents[2]
PACKAGED_SKILLS = REPO_ROOT / "src" / "papyrus_content" / "data" / "skills"
EDITOR = {"kind": "staff", "subject": "editor", "idToken": "token"}


def audience_of(folder: Path) -> str:
    return re.search(r"^  audience: (\w+)$", (folder / "SKILL.md").read_text(encoding="utf-8"), re.M).group(1)


def packaged(audience: str) -> set[str]:
    return {folder.name for folder in PACKAGED_SKILLS.iterdir() if audience_of(folder) == audience}


def ask(context, command: str) -> None:
    context.result = context.handler.handler({"operation": "call", "principal": EDITOR, "name": "papyrus", "arguments": connection_arguments({"command": command})}, None)
    context.answer = context.result["structuredContent"]


@given("a staff member is connected to a site's MCP server")
def connected(context):
    context.execute_steps("Given an editor connected to a site with MCP")


@when('the agent sends "{command}" to the papyrus tool')
def agent_runs(context, command):
    ask(context, command)


@when('"{command}" is sent to the papyrus tool')
def command_runs_on_tool(context, command):
    ask(context, command)


@when('"{line}" runs on the command line')
def command_runs_on_command_line(context, line):
    from papyrus_content import grammar_cli

    out, err = io.StringIO(), io.StringIO()
    environment = {name: value for name, value in os.environ.items() if not name.startswith(("PAPYRUS_", "AWS_"))}
    environment["PAPYRUS_PROVENANCE"] = '{"actorKind":"person"}'
    with patch.dict(os.environ, environment, clear=True):
        context.status = grammar_cli.run(shlex.split(line)[1:], out=out, err=err)
    context.command_line_output, context.command_line_error = out.getvalue(), err.getvalue()
    context.skill_name = shlex.split(line)[-1]


@then("every skill whose audience is editor is listed with its name and description")
def editor_skills_listed(context):
    listed = {item["name"]: item for item in context.answer["result"]["skills"]}
    assert set(listed) == packaged("editor"), (sorted(listed), sorted(packaged("editor")))
    assert all(item["description"].strip() and item["audience"] == "editor" for item in listed.values()), listed


@then("no skill whose audience is agent is listed")
def agent_skills_not_listed(context):
    names = {item["name"] for item in context.answer["result"]["skills"]}
    assert packaged("agent") and not names & packaged("agent"), names


@then("both print the same text")
def same_text(context):
    assert context.status == 0, context.command_line_error
    assert context.command_line_output.rstrip("\n") == context.answer["result"]["text"].rstrip("\n")


@then("that text is the file in the package's skills folder")
def text_is_the_file(context):
    assert context.answer["result"]["text"] == (PACKAGED_SKILLS / context.skill_name / "SKILL.md").read_text(encoding="utf-8")


@given('the skill "{name}" has a supporting file "{path}"')
def has_supporting_file(context, name, path):
    assert (PACKAGED_SKILLS / name / path).is_file()
    context.supporting = (name, path)


@then("the file's text is printed")
def file_text_printed(context):
    name, path = context.supporting
    assert context.answer["result"]["text"] == (PACKAGED_SKILLS / name / path).read_text(encoding="utf-8"), context.answer


@then('the tool refuses with "{code}" and the usage line "{usage}"')
def error_with_usage(context, code, usage):
    failure = context.answer["error"]
    assert context.answer["ok"] is False and failure["code"] == code and failure["usage"] == usage, failure


@then('the tool refuses with "{code}" and names "{text}"')
def error_names(context, code, text):
    failure = context.answer["error"]
    assert context.answer["ok"] is False and failure["code"] == code and text in failure["message"], failure


@then("the printed list has a line for each packaged skill with its audience")
def printed_list(context):
    assert context.status == 0, context.command_line_error
    for folder in PACKAGED_SKILLS.iterdir():
        assert re.search(rf"^{re.escape(folder.name)}\s+{audience_of(folder)}\s+\S", context.command_line_output, re.M), (folder.name, context.command_line_output)


def fenced(line: str) -> str:
    return f"# A skill\n\n```bash\n{line}\n```\n"


@given('a packaged skill contains the line "{line}"')
def skill_with_line(context, line):
    context.sample_skill = ("sample-skill", "agent", fenced(line), line)


@given('a skill whose audience is editor contains a "papyrus system" command that MCP does not serve')
def editor_skill_with_operator_command(context):
    line = "papyrus system pages project --all"
    context.sample_skill = ("sample-editor-skill", "editor", fenced(line), line)


@when("the skill checks run")
def skill_checks_run(context):
    from papyrus_content.skills import skill_problems

    name, audience, text, _line = context.sample_skill
    context.problems = skill_problems(name, audience, text)


@then("they fail and name the skill and the line")
def fail_naming_line(context):
    name, _audience, _text, line = context.sample_skill
    assert context.problems and all(name in problem and line in problem for problem in context.problems), context.problems


@then("they fail and name the skill and the command")
def fail_naming_command(context):
    fail_naming_line(context)


@when("the skill checks run on every packaged skill")
def checks_on_every_skill(context):
    from papyrus_content.skills import skill_names, skill_problems, skill_summary

    context.problems = []
    for name in skill_names():
        for file in sorted((PACKAGED_SKILLS / name).rglob("*.md")):
            context.problems += skill_problems(name, skill_summary(name)["audience"], file.read_text(encoding="utf-8"))


@then("they find nothing wrong")
def nothing_wrong(context):
    assert context.problems == [], context.problems


@when("the repository is searched for SKILL.md files")
def search_for_skill_files(context):
    found = {}
    for directory, folders, files in os.walk(REPO_ROOT):
        folders[:] = [folder for folder in folders if folder not in (".git", ".claude", "node_modules", "project", ".next", ".venv") and not (Path(directory) / folder).is_symlink()]
        if "SKILL.md" in files:
            found.setdefault(Path(directory).name, []).append(str(Path(directory).relative_to(REPO_ROOT)))
    context.skill_folders = found


@then("each skill name is found in exactly one real folder")
def one_real_folder_each(context):
    assert context.skill_folders and all(len(folders) == 1 for folders in context.skill_folders.values()), context.skill_folders


@then("the top-level skills folder does not exist")
def no_top_level_skills(context):
    assert not (REPO_ROOT / "skills").exists()
