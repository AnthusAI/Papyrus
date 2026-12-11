"""The app-shell CDK stack deployed by hand behind the typed change-set confirmation (story PPY-c22f15, features/app-shell-local-deploy.feature).

Nothing here calls AWS or the CDK: the cloud is the fake from test_local_operator.py, the synth and the CDK are a fake command runner, and git runs
against temporary repositories with a local bare remote.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_local_operator import ACCOUNT, OTHER, FakeCloud, Typed, change, deployment, git, lo, name_back, repos, sd  # noqa: E402,F401  (fixtures)

ROOT = Path(__file__).resolve().parents[3]
STACK = "demo-app-shell"


class FakeCloudWithOutputs(FakeCloud):
    def execute_change_set(self, stack, name):
        super().execute_change_set(stack, name)
        self.stacks[stack] = {"StackStatus": "UPDATE_COMPLETE", "Parameters": [], "Outputs": [{"OutputKey": "CmsAppId", "OutputValue": "SECRET-LOOKING-VALUE"}, {"OutputKey": "AdminUrl", "OutputValue": "x"}]}


class FakeTools:
    """Stands in for `npx papyrus-infra synth` and `npx aws-cdk deploy`: records each command; the CDK 'creates' the change set in the fake cloud."""

    def __init__(self, cloud, stack_names=(STACK,), synth_exit=0, cdk_exit=0):
        self.cloud, self.stack_names, self.synth_exit, self.cdk_exit = cloud, stack_names, synth_exit, cdk_exit
        self.commands, self.cwds = [], []

    def __call__(self, command, cwd=None, **kwargs):
        self.commands.append(command)
        self.cwds.append(cwd)
        if "papyrus-infra" in command:
            out = Path(command[command.index("--out") + 1])
            out.mkdir(parents=True, exist_ok=True)
            artifacts = {f"Construct-{n}": {"type": "aws:cloudformation:stack", "properties": {"stackName": n}} for n in self.stack_names}
            (out / "manifest.json").write_text(json.dumps({"version": "40.0.0", "artifacts": artifacts}))
            return SimpleNamespace(returncode=self.synth_exit)
        name = command[command.index("--change-set-name") + 1]
        self.cloud.log.append(f"cdk-create:{STACK}")
        if self.cdk_exit == 0:
            self.cloud.created.append({"stack": STACK, "name": name, "kind": "cdk", "role": ""})
        return SimpleNamespace(returncode=self.cdk_exit)


def make_ctx(tmp_path, cloud, stdin, tools, allowed=None):
    messages = []
    ctx = sd.Context(cloud, {"region": "us-east-1", "stacks": []}, allowed or [], lo.run_tag("abc1234"), root=tmp_path, out=messages.append, poll=10, env={},
                     runner=tools, confirm=lo.Confirmer(stdin, out=messages.append))
    ctx.messages = messages
    return ctx


def deploy(tmp_path, ctx):
    return sd.app_shell_local(ctx, STACK, "infra/site.json", tmp_path / "cdk.out", cwd=tmp_path)


def commands(tools, word):
    return [c for c in tools.commands if word in c]


# ------------------------------------------------------------------------------------------------------- the gate


def test_the_change_set_is_shown_and_executes_only_after_the_typed_name(tmp_path):
    cloud = FakeCloudWithOutputs()
    tools = FakeTools(cloud)
    ctx = make_ctx(tmp_path, cloud, Typed([name_back], cloud), tools)
    assert deploy(tmp_path, ctx) == "deployed"
    assert cloud.log.index("cdk-create:" + STACK) < cloud.log.index("execute:" + STACK)
    shown = "\n".join(ctx.messages)
    assert "Logical id" in shown and "AWS::SQS::Queue" in shown                        # the table
    assert cloud.created[0]["name"] in shown and cloud.created[0]["name"].startswith("papyrus-release-local-abc1234-")
    assert "AdminUrl, CmsAppId" in shown and "SECRET-LOOKING-VALUE" not in shown        # output names, never values


def test_the_cdk_is_told_to_create_the_change_set_and_not_to_execute_it(tmp_path):
    cloud = FakeCloudWithOutputs()
    tools = FakeTools(cloud)
    deploy(tmp_path, make_ctx(tmp_path, cloud, Typed([name_back], cloud), tools))
    synth, cdk = commands(tools, "papyrus-infra")[0], tools.commands[-1]
    assert synth[:4] == ["npx", "papyrus-infra", "synth", "--site"]
    assert cdk[cdk.index("--method") + 1] == "prepare-change-set"
    assert cdk[cdk.index("--change-set-name") + 1] == cloud.created[0]["name"]
    assert f"aws-cdk@{sd.CDK_VERSION}" in cdk and "--app" in cdk
    assert "direct" not in cdk and "change-set" not in cdk                                # the other two methods would execute
    assert all(cwd == tmp_path for cwd in tools.cwds)


@pytest.mark.parametrize("answers", [["wrong-name\n"], ["\n"], [], [lambda n: n.upper() + "\n"]], ids=["wrong", "empty", "eof", "case"])
def test_a_wrong_entry_deletes_our_change_set_and_executes_nothing(tmp_path, answers):
    cloud = FakeCloudWithOutputs()
    ctx = make_ctx(tmp_path, cloud, Typed(answers, cloud), FakeTools(cloud))
    with pytest.raises(sd.Stop, match="not confirmed"):
        deploy(tmp_path, ctx)
    assert f"execute:{STACK}" not in cloud.log and cloud.log[-1] == f"delete:{STACK}"



def test_the_chat_part_synthesizes_the_chat_stack_through_the_same_gate(tmp_path):
    cloud = FakeCloudWithOutputs()
    tools = FakeTools(cloud)
    ctx = make_ctx(tmp_path, cloud, Typed([name_back], cloud), tools)
    assert sd.app_shell_local(ctx, STACK, "infra/site.json", tmp_path / "cdk.out", cwd=tmp_path, part="chat") == "deployed"
    synth = commands(tools, "papyrus-infra")[0]
    assert synth[synth.index("--part") + 1] == "chat"
    assert cloud.log.index("cdk-create:" + STACK) < cloud.log.index("execute:" + STACK)


def test_the_shell_part_is_the_default_and_passes_no_part(tmp_path):
    cloud = FakeCloudWithOutputs()
    tools = FakeTools(cloud)
    deploy(tmp_path, make_ctx(tmp_path, cloud, Typed([name_back], cloud), tools))
    assert "--part" not in commands(tools, "papyrus-infra")[0]


@pytest.mark.parametrize("bad", [change("Queue", action="Remove"), change("Queue", replacement="True"), change("Queue", replacement="Conditional")])
def test_remove_and_replace_are_refused_before_any_prompt(tmp_path, bad):
    cloud = FakeCloudWithOutputs(changes=[bad])

    class Never(Typed):
        def readline(self):
            raise AssertionError("no prompt for a refused change set")

    ctx = make_ctx(tmp_path, cloud, Never([], cloud), FakeTools(cloud))
    with pytest.raises(sd.Stop, match="would be"):
        deploy(tmp_path, ctx)
    assert cloud.log[-1] == f"delete:{STACK}" and f"execute:{STACK}" not in cloud.log


def test_a_listed_replace_still_needs_the_typed_name(tmp_path):
    cloud = FakeCloudWithOutputs(changes=[change("Queue", replacement="True")])
    allowed = [{"stack": STACK, "logicalId": "Queue", "change": "Replace", "reason": "test"}]
    ctx = make_ctx(tmp_path, cloud, Typed(["no\n"], cloud), FakeTools(cloud), allowed=allowed)
    with pytest.raises(sd.Stop, match="not confirmed"):
        deploy(tmp_path, ctx)
    assert f"execute:{STACK}" not in cloud.log


def test_no_changes_is_reported_and_nothing_executes(tmp_path):
    cloud = FakeCloudWithOutputs(no_changes=True)
    ctx = make_ctx(tmp_path, cloud, Typed([], cloud), FakeTools(cloud))
    assert deploy(tmp_path, ctx) == "unchanged"
    assert f"execute:{STACK}" not in cloud.log and cloud.log[-1] == f"delete:{STACK}"
    assert any("no changes" in m for m in ctx.messages)


def test_a_cdk_that_made_no_change_set_is_no_changes(tmp_path):
    cloud = FakeCloudWithOutputs()

    def gone(stack, name):
        raise sd.AwsError("ChangeSetNotFound: the change set does not exist")

    cloud.describe_change_set = gone
    ctx = make_ctx(tmp_path, cloud, Typed([], cloud), FakeTools(cloud))
    assert deploy(tmp_path, ctx) == "unchanged"
    assert f"execute:{STACK}" not in cloud.log


def test_a_failed_cdk_run_executes_nothing(tmp_path):
    cloud = FakeCloudWithOutputs()
    ctx = make_ctx(tmp_path, cloud, Typed([name_back], cloud), FakeTools(cloud, cdk_exit=1))
    with pytest.raises(sd.Failed, match="prepare-change-set failed"):
        deploy(tmp_path, ctx)
    assert f"execute:{STACK}" not in cloud.log


def test_a_failed_synth_stops_before_the_cdk_runs(tmp_path):
    cloud = FakeCloudWithOutputs()
    tools = FakeTools(cloud, synth_exit=1)
    with pytest.raises(sd.Stop, match="synth failed"):
        deploy(tmp_path, make_ctx(tmp_path, cloud, Typed([name_back], cloud), tools))
    assert not commands(tools, "aws-cdk@" + sd.CDK_VERSION) and cloud.log == []


@pytest.mark.parametrize("names", [("demo-account-baseline",), (STACK, "demo-other"), ()], ids=["other-name", "two-stacks", "none"])
def test_an_assembly_that_is_not_exactly_the_one_stack_never_reaches_the_cdk_or_aws(tmp_path, names):
    cloud = FakeCloudWithOutputs()
    tools = FakeTools(cloud, stack_names=names)
    with pytest.raises(sd.Stop, match="expected"):
        deploy(tmp_path, make_ctx(tmp_path, cloud, Typed([name_back], cloud), tools))
    assert not commands(tools, "aws-cdk@" + sd.CDK_VERSION) and cloud.log == []


def test_a_stack_that_is_busy_or_failed_is_not_touched(tmp_path):
    cloud = FakeCloudWithOutputs(stacks={STACK: {"StackStatus": "UPDATE_IN_PROGRESS", "Parameters": []}})
    tools = FakeTools(cloud)
    with pytest.raises(sd.Stop, match="another change is running"):
        deploy(tmp_path, make_ctx(tmp_path, cloud, Typed([name_back], cloud), tools))
    assert not commands(tools, "aws-cdk@" + sd.CDK_VERSION)


def test_there_is_no_confirmation_less_path(tmp_path):
    cloud = FakeCloudWithOutputs()
    tools = FakeTools(cloud)
    ctx = make_ctx(tmp_path, cloud, Typed([], cloud), tools)
    ctx.confirm = None
    with pytest.raises(sd.Stop, match="never runs without a person"):
        deploy(tmp_path, ctx)
    assert tools.commands == [] and cloud.log == []


# ------------------------------------------------------------------------------------------------------- the command line


@pytest.fixture
def shell(deployment, monkeypatch):
    operator, cloud = deployment
    cloud.__class__ = FakeCloudWithOutputs
    (operator / "infra" / "site.json").write_text(json.dumps({"siteId": "demo", "aws": {"region": "eu-west-1"}}))
    git(operator, "add", "-A")
    git(operator, "commit", "-m", "site")
    git(operator, "push", "origin", "HEAD:main")
    tools = FakeTools(cloud)
    original = sd.Context
    monkeypatch.setattr(sd, "Context", lambda *a, **k: original(*a, runner=tools, **k))
    regions = []
    monkeypatch.setattr(sd, "AwsCli", lambda region: (regions.append(region), cloud)[1])
    monkeypatch.chdir(operator)
    return operator, cloud, tools, regions


def run_shell(*extra):
    return sd.main(["app-shell-local", "--site", "infra/site.json", "--stack-name", STACK, *extra])


def test_end_to_end_executes_after_the_name_is_typed_with_the_account_check_first(shell, monkeypatch, capsys):
    operator, cloud, tools, regions = shell
    monkeypatch.setattr(sys, "stdin", Typed([name_back], cloud))
    assert run_shell("--profile", "sso-demo") == 0
    assert cloud.log[0] == "account" and f"execute:{STACK}" in cloud.log
    assert regions == ["eu-west-1"] and sd.os.environ["AWS_PROFILE"] == "sso-demo"        # the region comes from the site file
    assert cloud.created[0]["name"].startswith(f"papyrus-release-local-{git(operator, 'rev-parse', '--short=7', 'HEAD')}-")
    assert "AWS::SQS::Queue" in capsys.readouterr().out
    out_dir = Path(tools.commands[0][tools.commands[0].index("--out") + 1])
    assert not out_dir.exists()                                                           # the temporary assembly is removed


def test_a_wrong_entry_exits_non_zero(shell, monkeypatch):
    _, cloud, _, _ = shell
    monkeypatch.setattr(sys, "stdin", Typed(["nope\n"], cloud))
    assert run_shell() == 2
    assert f"execute:{STACK}" not in cloud.log and cloud.log[-1] == f"delete:{STACK}"


def test_no_terminal_is_refused_before_any_aws_call_or_command(shell, monkeypatch, capsys):
    _, cloud, tools, regions = shell
    monkeypatch.setattr(sys, "stdin", Typed([name_back], cloud, tty=False))
    assert run_shell() == 2
    assert cloud.log == [] and tools.commands == []
    assert "terminal" in capsys.readouterr().out


def test_the_wrong_account_stops_everything_after_the_identity_read(shell, monkeypatch, capsys):
    _, cloud, tools, _ = shell
    cloud.acct = OTHER
    monkeypatch.setattr(sys, "stdin", Typed([name_back], cloud))
    assert run_shell() == 2
    assert cloud.log == ["account"] and tools.commands == []
    assert "different account" in capsys.readouterr().out


@pytest.mark.parametrize("make_stale", ["behind", "ahead", "dirty-infra", "dirty-lock"])
def test_a_stale_or_modified_checkout_is_refused_before_synth(shell, repos, monkeypatch, capsys, make_stale):
    operator, cloud, tools, _ = shell
    _, _, colleague = repos
    if make_stale == "behind":
        git(colleague, "pull", "--quiet")
        (colleague / "infra" / "new.yaml").write_text("x")
        git(colleague, "add", "-A")
        git(colleague, "commit", "-m", "colleague")
        git(colleague, "push", "origin", "HEAD:main")
    elif make_stale == "ahead":
        (operator / "mine.txt").write_text("x")
        git(operator, "add", "-A")
        git(operator, "commit", "-m", "mine")
    elif make_stale == "dirty-infra":
        (operator / "infra" / "site.json").write_text("{}")
    else:
        (operator / "package-lock.json").write_text("{}")
    monkeypatch.setattr(sys, "stdin", Typed([name_back], cloud))
    assert run_shell() == 2
    assert tools.commands == [] and not any(c.startswith(("cdk", "execute")) for c in cloud.log)
    assert re.search(r"pull first|push first|uncommitted", capsys.readouterr().out)


def test_there_is_no_flag_that_skips_the_confirmation():
    for flag in ("--yes", "--force", "--auto-approve", "--require-approval"):
        with pytest.raises(SystemExit):
            sd.main(["app-shell-local", "--site", "s", "--stack-name", "n", flag])


# ------------------------------------------------------------------------------------------------------- what stays as it was


def test_the_pinned_cdk_cli_is_the_same_in_the_script_the_package_and_the_workflow():
    package = json.loads((ROOT / "infra" / "amplify-app-shell" / "package.json").read_text())
    workflow = (ROOT / ".github" / "workflows" / "app-shell-deploy.yml").read_text()
    assert package["devDependencies"]["aws-cdk"] == sd.CDK_VERSION
    assert f"aws-cdk@{sd.CDK_VERSION} deploy" in workflow


def test_the_github_workflow_still_deploys_without_a_prompt_and_never_uses_the_local_command():
    workflow = (ROOT / ".github" / "workflows" / "app-shell-deploy.yml").read_text()
    assert "--require-approval never --method direct" in workflow
    assert "app-shell-local" not in workflow and "prepare-change-set" not in workflow
