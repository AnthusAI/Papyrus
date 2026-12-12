"""Local operator mode of the account pipeline (story PPY-f19db3, features/account-pipeline-local.feature).

Nothing here calls AWS: the cloud is a fake with the same methods as stack_deploy.AwsCli, and git runs against temporary repositories with a
local bare remote. The GitHub Actions mode is covered, unchanged, by test_stack_deploy.py and test_account_stacks.py.
"""
from __future__ import annotations

import importlib.util
import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
PIPELINE = ROOT / "infra" / "pipeline"
sys.path.insert(0, str(PIPELINE))   # stack_deploy imports local_operator and amplify_first_build by name, as the script does
spec = importlib.util.spec_from_file_location("stack_deploy_local", PIPELINE / "stack_deploy.py")
sd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sd)
import amplify_first_build as afb  # noqa: E402
import local_operator as lo  # noqa: E402

ACCOUNT = "5" * 12   # a made-up account id, built so no literal id is written down
OTHER = "4" * 12
TEMPLATE = """
Parameters:
  Name: {Type: String}
Resources:
  Queue: {Type: "AWS::SQS::Queue"}
"""


def change(logical, action="Modify", replacement="False", rtype="AWS::SQS::Queue"):
    return {"Type": "Resource", "ResourceChange": {"Action": action, "LogicalResourceId": logical, "ResourceType": rtype, "Replacement": replacement}}


class FakeCloud:
    """Same methods as AwsCli. `log` records the order of every call; `no_changes` makes the change set report nothing to do."""
    region = "us-east-1"

    def __init__(self, changes=None, no_changes=False, account=ACCOUNT, stacks=None):
        self.changes, self.no_changes, self.acct = changes if changes is not None else [change("Queue")], no_changes, account
        self.stacks = dict(stacks or {})
        self.created, self.log = [], []
        self.executed = False
        self.clock = 0.0

    def account(self):
        self.log.append("account")
        return self.acct

    def describe_stack(self, name):
        self.log.append("describe-stack")
        return self.stacks.get(name)

    def get_template(self, name):
        self.log.append("get-template")
        return TEMPLATE

    def list_change_sets(self, name):
        return []

    def create_change_set(self, stack, name, kind, template_url, parameters, capabilities, tags, role_arn, template_path=None, resources=None):
        self.log.append(f"create:{stack}")
        self.created.append({"stack": stack, "name": name, "kind": kind, "role": role_arn})
        self.executed = False

    def describe_change_set(self, stack, name):
        if self.no_changes:
            return {"Status": "FAILED", "StatusReason": "The submitted information didn't contain changes. Submit different information to create a change set."}
        return {"Status": "CREATE_COMPLETE", "ExecutionStatus": "EXECUTE_COMPLETE" if self.executed else "AVAILABLE", "Changes": self.changes}

    def change_set_events(self, stack, change_set_id):
        return []

    def delete_change_set(self, stack, name):
        self.log.append(f"delete:{stack}")

    def execute_change_set(self, stack, name):
        self.log.append(f"execute:{stack}")
        self.executed = True
        self.stacks[stack] = {"StackStatus": "UPDATE_COMPLETE", "Parameters": []}

    def stack_events(self, name):
        return []

    def sleep(self, seconds):
        self.clock += seconds

    def now(self):
        return self.clock


class Typed:
    """A standard input that answers each prompt with `answers[i]` (a callable gets the cloud's last change set name); isatty says it is a terminal."""

    def __init__(self, answers, cloud=None, tty=True):
        self.answers, self.cloud, self.tty = list(answers), cloud, tty
        self.reads = 0
        self.flushes = []   # the number of reads done before each flush, so a flush can be shown to come before the answer is read

    def flush(self, stdin):
        self.flushes.append(self.reads)

    def isatty(self):
        return self.tty

    def fileno(self):
        return 99

    def readline(self):
        self.reads += 1
        if not self.answers:
            return ""   # end of input
        answer = self.answers.pop(0)
        return (answer(self.cloud.created[-1]["name"]) if callable(answer) else answer)


@pytest.fixture(autouse=True)
def no_real_terminal_flush(monkeypatch):
    """The fake terminals have no real file descriptor, so the default flush's tcflush must not reach one."""
    monkeypatch.setattr(lo.termios, "tcflush", lambda fd, what: None)


def name_back(name):
    return name + "\n"


def make(tmp_path, cloud, stdin, allowed=None, stacks=None, **kwargs):
    (tmp_path / "q.yaml").write_text(TEMPLATE)
    stacks = stacks or [{"name": "demo-queue", "template": "q.yaml", "capabilities": [], "tags": {"owner": "x"}, "parameters": {"Name": "n"}}]
    config = {"region": "us-east-1", "serviceRoleName": "svc", "stacks": stacks}
    messages = []
    ctx = sd.Context(cloud, config, allowed or [], lo.run_tag("abc1234"), root=tmp_path, out=messages.append, poll=10, start_grace=60, execute_timeout=600,
                     env={}, confirm=lo.Confirmer(stdin, out=messages.append, flush=getattr(stdin, "flush", lambda s: None)), **kwargs)
    ctx.messages = messages
    return ctx


def apply_all(ctx):
    for cfg in sd.in_scope(ctx, sd.selected(ctx.config, None, "default")):
        sd.deploy_stack(ctx, cfg)


# ------------------------------------------------------------------------------------------------------- the confirmation


def test_typing_the_change_set_name_back_prints_the_table_and_executes(tmp_path):
    cloud = FakeCloud()
    ctx = make(tmp_path, cloud, Typed([name_back], cloud))
    apply_all(ctx)
    assert cloud.log.index("create:demo-queue") < cloud.log.index("execute:demo-queue")
    shown = "\n".join(ctx.messages)
    assert "Logical id" in shown and "Queue" in shown and "AWS::SQS::Queue" in shown      # the table was printed
    assert cloud.created[0]["name"] in shown and cloud.created[0]["name"].startswith("papyrus-release-local-abc1234-")


def test_input_typed_before_the_prompt_is_discarded_before_the_answer_is_read():
    stdin = Typed(["local-x\n"])
    assert lo.Confirmer(stdin, out=lambda m: None, flush=stdin.flush)("demo-queue", "local-x", []) is True
    assert stdin.flushes == [0]      # flushed once, before the first read


def test_the_default_flush_discards_pending_terminal_input_only_on_a_terminal(monkeypatch):
    calls = []
    monkeypatch.setattr(lo.termios, "tcflush", lambda fd, what: calls.append((fd, what)))

    class Tty:
        def __init__(self, tty):
            self.tty = tty

        def isatty(self):
            return self.tty

        def fileno(self):
            return 7

    lo.discard_pending_input(Tty(False))
    assert calls == []
    lo.discard_pending_input(Tty(True))
    assert calls == [(7, lo.termios.TCIFLUSH)]


@pytest.mark.parametrize("answers", [["wrong-name\n"], ["\n"], [], [lambda n: n.upper() + "\n"], [lambda n: " " + n + "\n"]], ids=["wrong", "empty", "eof", "case", "padded"])
def test_anything_but_the_exact_name_deletes_the_change_set_and_stops(tmp_path, answers):
    cloud = FakeCloud()
    ctx = make(tmp_path, cloud, Typed(answers, cloud))
    with pytest.raises(sd.Stop, match="not confirmed"):
        apply_all(ctx)
    assert "execute:demo-queue" not in cloud.log
    assert cloud.log[-1] == "delete:demo-queue"


def test_a_cancelled_stack_stops_before_the_next_stack_is_touched(tmp_path):
    cloud = FakeCloud()
    stacks = [{"name": f"demo-{n}", "template": "q.yaml", "capabilities": [], "tags": {}, "parameters": {"Name": "n"}} for n in ("one", "two")]
    ctx = make(tmp_path, cloud, Typed(["nope\n"], cloud), stacks=stacks)
    with pytest.raises(sd.Stop):
        apply_all(ctx)
    assert [c["stack"] for c in cloud.created] == ["demo-one"]


def test_each_stack_is_confirmed_on_its_own(tmp_path):
    cloud = FakeCloud()
    stacks = [{"name": f"demo-{n}", "template": "q.yaml", "capabilities": [], "tags": {}, "parameters": {"Name": "n"}} for n in ("one", "two")]
    ctx = make(tmp_path, cloud, Typed([name_back, name_back], cloud), stacks=stacks)
    apply_all(ctx)
    assert [c for c in cloud.log if c.startswith("execute")] == ["execute:demo-one", "execute:demo-two"]


@pytest.mark.parametrize("bad", [change("Queue", action="Remove"), change("Queue", action="Modify", replacement="True"), change("Queue", replacement="Conditional")])
def test_remove_and_replace_are_refused_and_the_operator_is_never_asked(tmp_path, bad):
    cloud = FakeCloud(changes=[bad])

    class Never(Typed):
        def readline(self):
            raise AssertionError("the operator must not be asked to confirm a refused change set")

    ctx = make(tmp_path, cloud, Never([], cloud))
    with pytest.raises(sd.Stop, match="would be"):
        apply_all(ctx)
    assert cloud.log[-1] == "delete:demo-queue" and "execute:demo-queue" not in cloud.log


def test_a_listed_replace_still_needs_the_typed_name(tmp_path):
    cloud = FakeCloud(changes=[change("Queue", replacement="True")])
    allowed = [{"stack": "demo-queue", "logicalId": "Queue", "change": "Replace", "reason": "test"}]
    ctx = make(tmp_path, cloud, Typed(["no\n"], cloud), allowed=allowed)
    with pytest.raises(sd.Stop, match="not confirmed"):
        apply_all(ctx)
    assert "execute:demo-queue" not in cloud.log


def test_a_change_set_with_no_changes_is_reported_deleted_and_the_next_stack_goes_on(tmp_path):
    cloud = FakeCloud(no_changes=True)
    stacks = [{"name": f"demo-{n}", "template": "q.yaml", "capabilities": [], "tags": {}, "parameters": {"Name": "n"}} for n in ("one", "two")]
    ctx = make(tmp_path, cloud, Typed([], cloud), stacks=stacks)
    apply_all(ctx)
    assert [c for c in cloud.log if c.startswith("delete")] == ["delete:demo-one", "delete:demo-two"]
    assert not any(c.startswith("execute") for c in cloud.log)
    assert sum("no changes" in m for m in ctx.messages) == 2


MIGRATED = """
Parameters:
  Name: {Type: String, AllowedPattern: "^[a-z]+$"}
Resources:
  Queue: {Type: "AWS::SQS::Queue"}
"""


class MigrationCloud(FakeCloud):
    """The stack stores TEMPLATE; the checkout's template only tightens the parameter, so CloudFormation's change set has no resource changes."""

    def __init__(self, **kwargs):
        super().__init__(changes=[], stacks={"demo-queue": {"StackStatus": "UPDATE_COMPLETE", "Parameters": [{"ParameterKey": "Name", "ParameterValue": "n"}]}}, **kwargs)


def test_a_parameter_change_with_no_resource_changes_is_shown_for_what_it_is_and_executes_only_when_typed(tmp_path):
    cloud = MigrationCloud()
    ctx = make(tmp_path, cloud, Typed([name_back], cloud))
    (tmp_path / "q.yaml").write_text(MIGRATED)
    apply_all(ctx)
    assert "execute:demo-queue" in cloud.log
    said = "\n".join(ctx.messages)
    assert 'No resource changes; the stored template and parameters change:\n- parameter Name: AllowedPattern (none) -> "^[a-z]+$"' in said
    assert said.index("No resource changes") < said.index("To execute it, type the change set name")


def test_a_parameter_change_with_no_resource_changes_is_deleted_unexecuted_on_a_wrong_answer(tmp_path):
    cloud = MigrationCloud()
    ctx = make(tmp_path, cloud, Typed(["no\n"], cloud))
    (tmp_path / "q.yaml").write_text(MIGRATED)
    with pytest.raises(sd.Stop, match="not confirmed"):
        apply_all(ctx)
    assert "execute:demo-queue" not in cloud.log and "delete:demo-queue" in cloud.log


def test_the_role_arn_option_replaces_the_configured_service_role(tmp_path):
    cloud = FakeCloud()
    arn = "arn:aws:iam::" + ACCOUNT + ":role/demo-cloudformation-roles"
    ctx = make(tmp_path, cloud, Typed([name_back], cloud), role_arn=arn)
    apply_all(ctx)
    assert cloud.created[0]["role"] == arn


CALLER_STACK = [{"name": "demo-queue", "template": "q.yaml", "capabilities": [], "tags": {}, "parameters": {"Name": "n"}, "callerCredentials": True}]


def test_a_caller_credentials_stack_passes_no_service_role_and_is_still_typed_back(tmp_path):
    cloud = FakeCloud()
    ctx = make(tmp_path, cloud, Typed([name_back], cloud), stacks=CALLER_STACK)
    apply_all(ctx)
    assert cloud.created[0]["role"] is None
    assert cloud.log.index("create:demo-queue") < cloud.log.index("execute:demo-queue")
    with pytest.raises(sd.Stop, match="not confirmed"):
        apply_all(ctx)


def test_a_caller_credentials_stack_refuses_the_github_mode_and_a_role_arn(tmp_path):
    cloud = FakeCloud()
    (tmp_path / "q.yaml").write_text(TEMPLATE)
    github = sd.Context(cloud, {"region": "us-east-1", "serviceRoleName": "svc", "stacks": CALLER_STACK}, [], "sha-1-1", root=tmp_path, out=lambda m: None, env={})
    with pytest.raises(sd.Stop, match="only local-apply"):
        sd.deploy_stack(github, CALLER_STACK[0])
    ctx = make(tmp_path, cloud, Typed([name_back], cloud), stacks=CALLER_STACK, role_arn="arn:aws:iam::" + ACCOUNT + ":role/x")
    with pytest.raises(sd.Stop, match="--role-arn"):
        apply_all(ctx)
    assert not cloud.created


@pytest.mark.parametrize("entry", [{"callerCredentials": "yes"}, {"callerCredentials": False}, {"callerCredentials": True, "serviceRoleName": "svc"}])
def test_caller_credentials_is_true_and_alone(entry):
    with pytest.raises(sd.Stop, match="callerCredentials"):
        sd.validate_config({"stacks": [{"name": "demo-queue", **entry}]})


def test_the_aws_wrapper_omits_the_role_only_when_there_is_none(tmp_path):
    calls = []
    cli = sd.AwsCli("us-east-1", run=lambda args, **kw: calls.append(args) or subprocess.CompletedProcess(args, 0, "{}", ""))
    cli.create_change_set("s", "c", "update", None, [], [], {}, None, template_path=tmp_path / "t.yaml")
    cli.create_change_set("s", "c", "update", None, [], [], {}, "arn:aws:iam::" + ACCOUNT + ":role/svc", template_path=tmp_path / "t.yaml")
    assert "--role-arn" not in calls[0] and "--role-arn" in calls[1]


def test_the_github_mode_has_no_confirmation_and_the_configured_role(tmp_path):
    cloud = FakeCloud()
    (tmp_path / "q.yaml").write_text(TEMPLATE)
    config = {"region": "us-east-1", "serviceRoleName": "svc", "stacks": [{"name": "demo-queue", "template": "q.yaml", "capabilities": [], "tags": {}, "parameters": {"Name": "n"}}]}
    ctx = sd.Context(cloud, config, [], "sha-1-1", root=tmp_path, out=lambda m: None, env={})
    sd.deploy_stack(ctx, config["stacks"][0])
    assert ctx.confirm is None and "execute:demo-queue" in cloud.log
    assert cloud.created[0]["role"] == f"arn:aws:iam::{ACCOUNT}:role/svc"


def test_render_table_lists_every_resource_change_aligned():
    table = lo.render_table([change("Queue"), change("LongerLogicalName", action="Remove", rtype="AWS::SNS::Topic"), {"Type": "Other"}])
    lines = table.splitlines()
    assert lines[0].split() == ["Action", "Logical", "id", "Type", "Replacement"]
    assert len(lines) == 4 and "LongerLogicalName" in lines[3] and "Remove" in lines[3]


# ------------------------------------------------------------------------------------------------------- git: a stale checkout


def git(cwd, *args):
    done = subprocess.run(["git", "-C", str(cwd), "-c", "user.email=tester", "-c", "user.name=t", *args], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


@pytest.fixture
def repos(tmp_path):
    """(remote bare repository, operator checkout, a second clone that plays a colleague pushing to origin)."""
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "--bare", "-b", "main", str(remote)], check=True, capture_output=True)
    seed = tmp_path / "seed"
    subprocess.run(["git", "clone", str(remote), str(seed)], check=True, capture_output=True)
    (seed / "infra").mkdir()
    (seed / "infra" / "stacks.json").write_text("{}")
    (seed / "README.md").write_text("x")
    git(seed, "add", "-A")
    git(seed, "commit", "-m", "first")
    git(seed, "push", "origin", "HEAD:main")
    operator, colleague = tmp_path / "operator", tmp_path / "colleague"
    for clone in (operator, colleague):
        subprocess.run(["git", "clone", str(remote), str(clone)], check=True, capture_output=True)
    return remote, operator, colleague


def test_a_current_clean_checkout_passes_and_returns_the_short_sha(repos):
    _, operator, _ = repos
    sha = lo.check_checkout(operator, ["infra"], allow_ahead=False)
    assert sha == git(operator, "rev-parse", "--short=7", "HEAD")


def test_behind_origin_is_refused_with_pull_first(repos):
    _, operator, colleague = repos
    (colleague / "infra" / "new.yaml").write_text("x")
    git(colleague, "add", "-A")
    git(colleague, "commit", "-m", "colleague")
    git(colleague, "push", "origin", "HEAD:main")
    with pytest.raises(lo.Refused, match="pull first"):
        lo.check_checkout(operator, ["infra"])      # fetches by itself: the operator never ran `git fetch`


def test_diverged_is_refused_with_pull_first(repos):
    _, operator, colleague = repos
    (colleague / "other.txt").write_text("x")
    git(colleague, "add", "-A")
    git(colleague, "commit", "-m", "colleague")
    git(colleague, "push", "origin", "HEAD:main")
    (operator / "mine.txt").write_text("x")
    git(operator, "add", "-A")
    git(operator, "commit", "-m", "mine")
    with pytest.raises(lo.Refused, match="diverged.*pull first"):
        lo.check_checkout(operator, ["infra"])


def test_unpushed_commits_are_refused_for_apply_and_allowed_for_plan(repos):
    _, operator, _ = repos
    (operator / "mine.txt").write_text("x")
    git(operator, "add", "-A")
    git(operator, "commit", "-m", "mine")
    assert lo.check_checkout(operator, ["infra"], allow_ahead=True)
    with pytest.raises(lo.Refused, match="push first"):
        lo.check_checkout(operator, ["infra"], allow_ahead=False)


@pytest.mark.parametrize("edit", ["modify", "untracked"])
def test_uncommitted_infra_files_are_refused_and_named(repos, edit):
    _, operator, _ = repos
    if edit == "modify":
        (operator / "infra" / "stacks.json").write_text('{"changed": true}')
    else:
        (operator / "infra" / "draft.yaml").write_text("x")
    with pytest.raises(lo.Refused) as caught:
        lo.check_checkout(operator, ["infra"])
    assert "infra/" in str(caught.value) and ("stacks.json" in str(caught.value) or "draft.yaml" in str(caught.value))


def test_changes_outside_infra_do_not_block(repos):
    _, operator, _ = repos
    (operator / "README.md").write_text("edited")
    assert lo.check_checkout(operator, ["infra"])


def test_a_branch_with_no_upstream_is_refused(repos):
    _, operator, _ = repos
    git(operator, "checkout", "-b", "scratch")
    with pytest.raises(lo.Refused, match="no upstream"):
        lo.check_checkout(operator, ["infra"])


def test_a_directory_that_is_not_a_checkout_is_refused(tmp_path):
    with pytest.raises(lo.Refused, match="not a git checkout"):
        lo.check_checkout(tmp_path, ["infra"])


def test_run_tag_names_local_the_sha_and_a_timestamp():
    from datetime import datetime, timezone
    assert lo.run_tag("abc1234", datetime(2026, 11, 30, 9, 8, 7, tzinfo=timezone.utc)) == "local-abc1234-20261130T090807Z"


# ------------------------------------------------------------------------------------------------------- the command line


@pytest.fixture
def deployment(repos, monkeypatch):
    """A deployment checkout with a config, a fake AwsCli and no GITHUB_* variables."""
    _, operator, _ = repos
    (operator / "infra" / "q.yaml").write_text(TEMPLATE)
    (operator / "infra" / "stacks.json").write_text(json.dumps({
        "region": "us-east-1", "serviceRoleName": "svc", "root": "..",
        "stacks": [{"name": "demo-queue", "template": "infra/q.yaml", "capabilities": [], "tags": {}, "parameters": {"Name": "n"}}]}))
    (operator / "infra" / "allowed-changes.json").write_text(json.dumps({"allowed": []}))
    git(operator, "add", "-A")
    git(operator, "commit", "-m", "config")
    git(operator, "push", "origin", "HEAD:main")
    for var in ("GITHUB_SHA", "GITHUB_RUN_ID", "GITHUB_OUTPUT", "GITHUB_STEP_SUMMARY", "AWS_ACCOUNT_ID"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("AWS_PROFILE", "placeholder")   # main(--profile) writes AWS_PROFILE; setting it here makes monkeypatch restore the real state afterwards
    monkeypatch.setenv("PAPYRUS_AWS_ACCOUNT_ID", ACCOUNT)
    monkeypatch.setattr(sd, "ROOT", operator)    # the deployment checkout holds its own templates here; the Papyrus checkout check has its own test
    cloud = FakeCloud()
    monkeypatch.setattr(sd, "AwsCli", lambda region: cloud)
    return operator, cloud


def run_main(operator, *argv):
    return sd.main([argv[0], "--config", str(operator / "infra" / "stacks.json"), *argv[1:]])


def test_local_apply_end_to_end_executes_after_the_name_is_typed(deployment, monkeypatch, capsys):
    operator, cloud = deployment
    monkeypatch.setattr(sys, "stdin", Typed([name_back], cloud))
    assert run_main(operator, "local-apply", "--profile", "sso-demo") == 0
    assert cloud.log[0] == "account"                       # the identity check is the first AWS call
    assert "execute:demo-queue" in cloud.log
    assert cloud.created[0]["name"].startswith(f"papyrus-release-local-{git(operator, 'rev-parse', '--short=7', 'HEAD')}-")
    assert sd.os.environ["AWS_PROFILE"] == "sso-demo"
    assert "AWS::SQS::Queue" in capsys.readouterr().out


def test_local_apply_with_a_wrong_answer_exits_non_zero_and_executes_nothing(deployment, monkeypatch):
    operator, cloud = deployment
    monkeypatch.setattr(sys, "stdin", Typed(["nope\n"], cloud))
    assert run_main(operator, "local-apply") == 2
    assert "execute:demo-queue" not in cloud.log and cloud.log[-1] == "delete:demo-queue"


def test_local_apply_refuses_without_a_terminal_before_any_aws_call(deployment, monkeypatch, capsys):
    operator, cloud = deployment
    monkeypatch.setattr(sys, "stdin", Typed([name_back], cloud, tty=False))
    assert run_main(operator, "local-apply") == 2
    assert cloud.log == []
    assert "terminal" in capsys.readouterr().out


def test_there_is_no_flag_that_skips_the_confirmation():
    with pytest.raises(SystemExit):
        sd.main(["local-apply", "--yes"])
    with pytest.raises(SystemExit):
        sd.main(["local-apply", "--auto-approve"])


def test_the_wrong_account_stops_before_any_other_call(deployment, monkeypatch, capsys):
    operator, cloud = deployment
    cloud.acct = OTHER
    monkeypatch.setattr(sys, "stdin", Typed([name_back], cloud))
    for argv in (["local-apply"], ["plan", "--local"]):
        assert run_main(operator, *argv) == 2
        assert cloud.log == ["account"]
        cloud.log.clear()
    assert "different account" in capsys.readouterr().out


def test_no_expected_account_stops_before_any_aws_call_but_the_identity_read(deployment, monkeypatch):
    operator, cloud = deployment
    monkeypatch.delenv("PAPYRUS_AWS_ACCOUNT_ID")
    monkeypatch.setattr(sys, "stdin", Typed([name_back], cloud))
    assert run_main(operator, "local-apply") == 2
    assert cloud.log == []


def test_a_stale_checkout_stops_plan_and_apply_with_exit_2(deployment, repos, monkeypatch, capsys):
    operator, cloud = deployment
    _, _, colleague = repos
    git(colleague, "pull", "--quiet")
    (colleague / "infra" / "new.yaml").write_text("x")
    git(colleague, "add", "-A")
    git(colleague, "commit", "-m", "colleague")
    git(colleague, "push", "origin", "HEAD:main")
    monkeypatch.setattr(sys, "stdin", Typed([name_back], cloud))
    for argv in (["local-apply"], ["plan", "--local"]):
        assert run_main(operator, *argv) == 2
    assert not any(c.startswith(("create", "execute")) for c in cloud.log)
    assert "pull first" in capsys.readouterr().out


def test_plan_runs_from_a_developer_machine_and_creates_nothing(deployment, monkeypatch, capsys):
    operator, cloud = deployment
    cloud.stacks["demo-queue"] = {"StackStatus": "CREATE_COMPLETE", "Parameters": []}
    assert run_main(operator, "plan", "--local", "--profile", "sso-demo") == 0
    assert not any(c.startswith(("create", "execute", "delete")) for c in cloud.log)
    assert "### demo-queue" in capsys.readouterr().out


def test_the_github_plan_does_not_check_the_checkout_or_the_local_account_variable(deployment, monkeypatch):
    operator, cloud = deployment
    monkeypatch.delenv("PAPYRUS_AWS_ACCOUNT_ID")
    monkeypatch.setenv("AWS_ACCOUNT_ID", ACCOUNT)
    (operator / "infra" / "dirty.yaml").write_text("x")      # a dirty tree: only local mode refuses it
    assert run_main(operator, "plan") == 0


# ------------------------------------------------------------------------------------------------------- first build by hand


class FakeAmplify:
    def __init__(self, ready=True):
        self.ready, self.calls = ready, []
        self.jobs = []

    def stack_outputs(self, stack):
        self.calls.append("describe-stacks")
        return {"CmsAppId": "d" + "1" * 10}   # built, so no literal app id is written down

    def get_app(self, app_id):
        return {"repository": "https://example.invalid/o/r" if self.ready else ""}

    def parameter_names(self, prefix):
        return [f"{prefix}main/GOOGLE_CLIENT_ID", f"{prefix}main/GOOGLE_CLIENT_SECRET"]

    def get_branch(self, app_id, branch):
        return {"environmentVariables": {}}

    def update_branch_variables(self, app_id, branch, variables):
        self.calls.append("update-branch")

    def list_jobs(self, app_id, branch):
        return list(self.jobs)

    def get_job(self, app_id, branch, job_id):
        return {"status": "SUCCEED"}

    def start_job(self, app_id, branch, commit_id, message):
        self.calls.append(f"start-job {message} {commit_id}")
        self.jobs.insert(0, {"jobId": str(len(self.jobs)), "commitMessage": message, "status": "SUCCEED"})
        return str(len(self.jobs) - 1)


def capture_reports(monkeypatch):
    real = afb.Reporter
    monkeypatch.setattr(afb, "Reporter", lambda path=None: real(path, out=sys.stdout))     # the default out is bound at import; bind it now so capsys sees it


@pytest.fixture
def amplify(deployment, monkeypatch):
    operator, cloud = deployment
    fake = FakeAmplify()
    monkeypatch.setattr(afb, "AmplifyCli", lambda region: fake)
    monkeypatch.setattr(afb.time, "sleep", lambda s: None)
    capture_reports(monkeypatch)
    return operator, cloud, fake


def test_first_build_check_reports_readiness_without_github_and_without_a_checkout_check(amplify, capsys):
    operator, cloud, fake = amplify
    (operator / "infra" / "dirty.yaml").write_text("x")      # check only reads: a dirty tree does not matter
    assert run_main(operator, "first-build", "check", "--stack-name", "demo-cms", "--profile", "sso-demo") == 0
    assert "ready to start" in capsys.readouterr().out
    assert cloud.log == ["account"]


def test_first_build_check_says_what_is_missing(amplify, capsys):
    operator, _, fake = amplify
    fake.ready = False
    assert run_main(operator, "first-build", "check", "--stack-name", "demo-cms") == 0
    out = capsys.readouterr().out
    assert "not ready" in out and "no repository connected" in out


def test_first_build_run_does_both_passes_for_the_checkout_head_and_is_resumable(amplify, capsys):
    operator, cloud, fake = amplify
    head = git(operator, "rev-parse", "HEAD")
    assert run_main(operator, "first-build", "run", "--stack-name", "demo-cms") == 0
    starts = [c for c in fake.calls if c.startswith("start-job")]
    assert starts == [f"start-job {afb.PASS_1_MESSAGE} {head}", f"start-job {afb.PASS_2_MESSAGE} {head}"]
    assert run_main(operator, "first-build", "run", "--stack-name", "demo-cms") == 0       # pass 2 succeeded: nothing more starts
    assert [c for c in fake.calls if c.startswith("start-job")] == starts
    assert "done" in capsys.readouterr().out


def test_first_build_run_refuses_a_stale_checkout_and_the_wrong_account(amplify):
    operator, cloud, fake = amplify
    (operator / "infra" / "dirty.yaml").write_text("x")
    assert run_main(operator, "first-build", "run", "--stack-name", "demo-cms") == 2
    (operator / "infra" / "dirty.yaml").unlink()
    cloud.acct = OTHER
    assert run_main(operator, "first-build", "run", "--stack-name", "demo-cms") == 2
    assert fake.calls == []


def test_amplify_first_build_runs_on_its_own_with_a_profile_and_no_github_environment(monkeypatch, capsys):
    for var in ("GITHUB_OUTPUT", "GITHUB_SHA"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("AWS_PROFILE", "placeholder")   # the --profile below writes AWS_PROFILE; monkeypatch restores it afterwards
    capture_reports(monkeypatch)
    fake = FakeAmplify()
    assert afb.main(["run", "--stack-name", "demo-cms", "--commit-id", "abc1234", "--profile", "sso-demo"], cli=fake, sleeper=lambda s: None) == 0
    assert afb.os.environ["AWS_PROFILE"] == "sso-demo"
    assert afb.main(["check", "--stack-name", "demo-cms"], cli=fake) == 0
    assert "ready to start" in capsys.readouterr().out


# ------------------------------------------------------------------------------------------------------- the local baseline


def load_template(name):
    return sd.parse_template((ROOT / "infra" / "account" / name).read_text(encoding="utf-8"))


def test_the_local_baseline_has_no_oidc_provider_and_no_github_principal():
    template = load_template("baseline-local.yaml")
    resources = template["Resources"]
    assert set(resources) == {"CloudFormationServiceRole", "CloudFormationRolesServiceRole"}
    assert not [n for n, r in resources.items() if r["Type"] == "AWS::IAM::OIDCProvider"]
    # see account-baseline-shared-account.feature and account-shared-services.feature
    assert set(template["Parameters"]) == {"Prefix", "ZoneId", "RecordNamePatterns", "AllowPlaceholderSite", "SesIdentityDomains", "AllowSharedServices"}
    for name, resource in resources.items():
        assert resource["Type"] == "AWS::IAM::Role"
        for statement in resource["Properties"]["AssumeRolePolicyDocument"]["Statement"]:
            assert statement["Principal"] == {"Service": "cloudformation.amazonaws.com"}, name   # trusts CloudFormation, never a federated identity
            assert statement["Action"] == "sts:AssumeRole"
    text = json.dumps({"Resources": resources, "Outputs": template["Outputs"]}).lower()
    for forbidden in ("githubusercontent", "oidc", "assumerolewithwebidentity", "federated", "repo:"):
        assert forbidden not in text


def test_the_local_service_roles_are_the_ones_the_github_baseline_creates():
    github, local = load_template("baseline.yaml")["Resources"], load_template("baseline-local.yaml")["Resources"]
    assert local["CloudFormationServiceRole"] == github["CloudFormationServiceRole"]


def test_the_local_roles_role_manages_only_the_two_service_roles():
    statements = load_template("baseline-local.yaml")["Resources"]["CloudFormationRolesServiceRole"]["Properties"]["Policies"][0]["PolicyDocument"]["Statement"]
    assert len(statements) == 1
    resources = json.dumps(statements[0]["Resource"])
    assert "-cloudformation-roles" in resources and "github" not in resources.lower() and "oidc" not in resources.lower()


def test_the_default_baseline_still_has_the_github_provider():
    template = load_template("baseline.yaml")
    assert template["Resources"]["GithubOidcProvider"]["Type"] == "AWS::IAM::OIDCProvider"
    assert "GithubRepository" in template["Parameters"]


def test_a_config_can_apply_the_local_baseline_through_the_roles_service_role(tmp_path):
    cloud = FakeCloud()
    stack = {"name": "demo-account-roles", "template": "papyrus:infra/account/baseline-local.yaml", "group": "roles", "capabilities": ["CAPABILITY_NAMED_IAM"],
             "serviceRoleName": "demo-cloudformation-roles", "tags": {}, "parameters": {"Prefix": "demo"}}
    config = {"region": "us-east-1", "serviceRoleName": "demo-cloudformation", "stacks": [stack]}
    sd.validate_config(config)
    messages = []
    ctx = sd.Context(cloud, config, [], lo.run_tag("abc1234"), root=tmp_path, out=messages.append, env={}, confirm=lo.Confirmer(Typed([name_back], cloud), out=messages.append))
    assert sd.selected(config, None, "default") == []                      # not in the account stacks' run: apply it on purpose
    sd.deploy_stack(ctx, sd.selected(config, None, "roles")[0])
    assert cloud.created[0]["role"] == f"arn:aws:iam::{ACCOUNT}:role/demo-cloudformation-roles"
    assert "execute:demo-account-roles" in cloud.log


def test_a_modified_papyrus_checkout_is_refused_when_the_templates_come_from_it(deployment, repos, monkeypatch, tmp_path, capsys):
    operator, cloud = deployment
    tool = tmp_path / "papyrus-tool"
    subprocess.run(["git", "clone", str(repos[0]), str(tool)], check=True, capture_output=True)
    (tool / "infra" / "account").mkdir(parents=True)
    (tool / "infra" / "account" / "dns.yaml").write_text("x")      # an uncommitted template: what would be applied is not what Git holds
    monkeypatch.setattr(sd, "ROOT", tool)
    assert run_main(operator, "plan", "--local") == 2
    assert "Papyrus checkout" in capsys.readouterr().out and cloud.log == ["account"]
