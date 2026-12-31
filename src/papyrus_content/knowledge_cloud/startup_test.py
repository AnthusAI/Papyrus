import json
from pathlib import Path
from unittest import mock

import pytest
from moto import mock_aws

from .. import grammar_cli
from .config import STAGES
from .fakes import make_run
from .stages import run_stage

COMMAND_LINE_ENVIRONMENT = json.loads((Path(__file__).resolve().parents[3] / "infra" / "knowledge-run" / "command-line-environment.json").read_text())
CONTAINER_COMMAND_PREFIX = ["knowledge", "runs", "run-cloud-stage", "--stage"]
ENVIRONMENT_VARIABLES_THE_TEST_OWNS = ("PAPYRUS_PROVENANCE", "PAPYRUS_GRAPHQL_AUTH", "PAPYRUS_ACTOR_KIND", "PAPYRUS_SITE")


@pytest.fixture(autouse=True)
def aws(monkeypatch):
    for name, value in {"AWS_ACCESS_KEY_ID": "t", "AWS_SECRET_ACCESS_KEY": "t", "AWS_DEFAULT_REGION": "us-east-1"}.items():
        monkeypatch.setenv(name, value)
    for name in ENVIRONMENT_VARIABLES_THE_TEST_OWNS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", "/nonexistent-home-of-a-container")
    with mock_aws():
        yield


def papyrus_commands_of_every_stage(tmp_path):
    from .fakes import FakeShell

    commands: list[tuple[list[str], dict]] = []
    for stage in STAGES:
        run, shell = make_run(tmp_path / stage)
        for earlier in STAGES[: STAGES.index(stage)]:
            run_stage(earlier, run)
        run_stage(stage, run)
        commands += [(call, env) for call, env in zip(shell.calls, shell.envs) if call[0] == "papyrus"]
    return commands


def start_through_the_real_command_line(arguments: list[str], environment: dict) -> tuple[int, list[tuple[str, list[str]]]]:
    dispatched: list[tuple[str, list[str]]] = []

    def record_dispatch(verb, argv):
        dispatched.append((verb.words, list(argv)))
        return 0

    def record_run_command(principal, verb, arguments, *, staff):
        dispatched.append((verb.words, sorted(arguments)))
        return {}

    with mock.patch.dict("os.environ", environment, clear=False), mock.patch.object(grammar_cli, "_call_function", record_dispatch), \
            mock.patch("papyrus_content.command_runner.run_command", record_run_command), \
            mock.patch("papyrus_content.graphql_authoring.create_authoring_client", lambda *args, **kwargs: (mock.MagicMock(), {})):
        return grammar_cli.run(arguments), dispatched


@pytest.mark.parametrize("stage", STAGES)
def test_the_container_command_of_every_stage_starts_with_the_environment_the_stack_sets(stage):
    code, dispatched = start_through_the_real_command_line([*CONTAINER_COMMAND_PREFIX, stage], dict(COMMAND_LINE_ENVIRONMENT))
    assert code == 0, f"papyrus knowledge runs run-cloud-stage --stage {stage} did not start"
    assert [words for words, _ in dispatched] == ["knowledge runs run-cloud-stage"]


def test_every_papyrus_command_a_stage_runs_starts_in_the_task_environment(tmp_path):
    commands = papyrus_commands_of_every_stage(tmp_path)
    assert len(commands) >= 10, "the stages should run the export, import, snapshot, wiki and projection commands"
    refused = []
    for call, command_environment in commands:
        environment = {**COMMAND_LINE_ENVIRONMENT, **{name: value for name, value in command_environment.items() if name.startswith("PAPYRUS_")}}
        code, dispatched = start_through_the_real_command_line(call[1:], environment)
        if code != 0 or not dispatched:
            refused.append(" ".join(call[:5]))
    assert not refused, f"these stage commands do not start in the task's environment: {sorted(set(refused))}"


def test_without_a_declared_actor_the_command_line_refuses_which_is_what_the_stack_must_prevent():
    code, dispatched = start_through_the_real_command_line([*CONTAINER_COMMAND_PREFIX, "corpus-sync"], {"PAPYRUS_GRAPHQL_AUTH": "iam"})
    assert code != 0 and not dispatched
