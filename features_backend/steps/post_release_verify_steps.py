"""Post-release verification (papyrus system release verify) with a fake command runner and a fake CloudWatch Logs client."""
import io
import tempfile
from pathlib import Path

from behave import given, when, then

from papyrus.operator import release_verify as rv


class FakeLogs:
    def __init__(self, groups):
        self.groups = groups

    def get_paginator(self, name):
        groups = self.groups

        class Pages:
            def paginate(self, **kwargs):
                if name == "describe_log_groups":
                    return [{"logGroups": [{"logGroupName": g} for g in groups if g.startswith(kwargs["logGroupNamePrefix"])]}]
                return [{"events": [{"message": m} for m in groups[kwargs["logGroupName"]]]}]

        return Pages()


def _write(context, checks_yaml):
    directory = tempfile.TemporaryDirectory()
    context.add_cleanup(directory.cleanup)
    path = Path(directory.name) / "checks.yaml"
    path.write_text("checks:\n" + checks_yaml)
    context.checks_path = path
    context.exit_code, context.output, context.logs = 0, "", {}
    context.commands = []


def _entry(identifier, site, kind, extra, since=""):
    since_line = f"    since_version: {since}\n" if since else ""
    return f"  - id: {identifier}\n    site: {site}\n    proves: ['#1']\n    kind: {kind}\n    pass: it works\n{since_line}{extra}"


@given('a checks file with a check that "{command}" answers within 25 seconds')
def step_timed(context, command):
    _write(context, _entry("timed", "mom.example", "exit_within", f"    command: {command}\n    max_seconds: 25\n"))


@given('a checks file with a check that the help lists "{text}"')
def step_help(context, text):
    _write(context, _entry("help", "anth.example", "output_contains", f"    command: papyrus --site {{site}} help\n    text: {text}\n"))


@given("a checks file with a manual check")
def step_manual(context):
    _write(context, _entry("manual", "mom.example", "manual", ""))


@given('a checks file with a log check for "{pattern}" in the log groups starting "{prefix}"')
def step_logs(context, pattern, prefix):
    _write(context, _entry("logs", "mom.example", "logs_absent", f"    log_group_prefix: {prefix}\n    pattern: {pattern}\n    hours: 24\n"))


@given('the log group "{group}" holds the message "{message}"')
def step_group(context, group, message):
    context.logs[group] = [message]


@given('a checks file with a check for the site "{site}" and a check for all sites')
def step_sites(context, site):
    _write(context, _entry("one-site", site, "manual", "") + _entry("everywhere", "all", "manual", ""))


@given('a checks file with a check since version "{old}" and a check since version "{new}"')
def step_versions(context, old, new):
    _write(context, _entry("old", "all", "manual", "", old) + _entry("new", "all", "manual", "", new))


@given("the command answers with exit code {code:d}")
def step_exit(context, code):
    context.exit_code = code


@given('the command answers with exit code {code:d} and the output "{output}"')
def step_exit_output(context, code, output):
    context.exit_code, context.output = code, output


def _verify(context, argv):
    def runner(command):
        context.commands.append(command)
        return rv.Completed(context.exit_code, context.output)

    out = io.StringIO()
    context.status = rv.verify_command(["--checks", str(context.checks_path), *argv], runner=runner, logs_factory=lambda: FakeLogs(context.logs), out=out)
    context.printed = out.getvalue()


@when('the release owner verifies the release for the site "{site}"')
def step_verify(context, site):
    _verify(context, ["--site", site])


@when('the release owner verifies the release since version "{version}"')
def step_verify_since(context, version):
    _verify(context, ["--since-version", version])


@then("the release check passes")
def step_passes(context):
    assert context.printed.startswith("PASS"), context.printed


@then("the release check fails")
def step_fails(context):
    assert context.printed.startswith("FAIL"), context.printed


@then("the release check is manual")
def step_is_manual(context):
    assert context.printed.startswith("MANUAL") and context.status == 0, context.printed


@then("the command exits with status {code:d}")
def step_status(context, code):
    assert context.status == code, context.status


@then("the evidence shows the command that ran")
def step_evidence(context):
    assert "$ papyrus --site mom.example announcements history list" in context.printed, context.printed


@then('the evidence shows the message "{message}"')
def step_message(context, message):
    assert message in context.printed, context.printed


@then("only the check for all sites ran")
def step_only_all(context):
    assert "everywhere" in context.printed and "one-site" not in context.printed, context.printed


@then('only the check since version "{version}" ran')
def step_only_since(context, version):
    assert "new" in context.printed.split() and " old " not in context.printed, context.printed
