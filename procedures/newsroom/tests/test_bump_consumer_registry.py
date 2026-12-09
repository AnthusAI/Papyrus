"""bump_consumer waits for npm to serve a just-published version, and says why when the new papyrus-infra cannot print the build spec."""
import importlib.util
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / "infra" / "pipeline" / "bump_consumer.py"
spec = importlib.util.spec_from_file_location("bump_consumer_registry", SCRIPT)
bump = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bump)


def completed(returncode=0, stdout="", stderr=""):
    return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout, stderr=stderr)


def scripted(monkeypatch, *results):
    """Make subprocess.run return the given results in order, and record each command."""
    calls, queue = [], list(results)

    def fake_run(args, **kwargs):
        calls.append(args)
        return queue.pop(0)

    monkeypatch.setattr(bump.subprocess, "run", fake_run)
    return calls


class Clock:
    def __init__(self):
        self.now = 0.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


@pytest.fixture
def clock(monkeypatch):
    fake = Clock()
    monkeypatch.setattr(bump.time, "monotonic", fake.monotonic)
    monkeypatch.setattr(bump.time, "sleep", fake.sleep)
    return fake


def test_a_failed_print_exits_with_the_commands_stderr(tmp_path, monkeypatch):
    scripted(monkeypatch, completed(1, stderr="\nnpm error code ETARGET\nnpm error notarget No matching version found for @anthusai/papyrus@5.181.1.\n\n"))
    with pytest.raises(SystemExit) as stopped:
        bump.regenerate_buildspec(tmp_path, "5.181.1", "cms-production")
    message = str(stopped.value)
    assert message.startswith("papyrus-infra 5.181.1 could not print the cms-production build spec")
    assert message.endswith("npm error code ETARGET\nnpm error notarget No matching version found for @anthusai/papyrus@5.181.1.")


def test_a_long_error_keeps_only_its_last_lines(tmp_path, monkeypatch):
    scripted(monkeypatch, completed(1, stderr="\n".join(f"line {n}" for n in range(100))))
    with pytest.raises(SystemExit) as stopped:
        bump.regenerate_buildspec(tmp_path, "1.1.0", "reader")
    assert "line 99" in str(stopped.value) and "line 79" not in str(stopped.value) and "line 80" in str(stopped.value)


def test_an_empty_spec_with_no_output_says_so(tmp_path, monkeypatch):
    scripted(monkeypatch, completed(0, stdout=""))
    with pytest.raises(SystemExit) as stopped:
        bump.regenerate_buildspec(tmp_path, "1.1.0", "reader")
    assert "exit code 0, no output" in str(stopped.value)


def test_a_printed_spec_is_returned(tmp_path, monkeypatch):
    scripted(monkeypatch, completed(0, stdout="version: 1\n"))
    assert bump.regenerate_buildspec(tmp_path, "1.1.0", "reader") == "version: 1\n"


def test_waiting_returns_once_npm_view_returns_the_version(tmp_path, monkeypatch, clock):
    calls = scripted(monkeypatch,
                     completed(1, stderr="npm error code E404\nnpm error 404 No match found for version 1.1.0"),
                     completed(0, stdout=""),
                     completed(0, stdout="1.1.0\n"))
    bump.wait_for_npm(tmp_path, "1.1.0", wait=300, poll=10)
    assert calls == [["npm", "view", "@anthusai/papyrus@1.1.0", "version"]] * 3
    assert clock.now == 20


def test_waiting_stops_with_a_clear_message_after_the_bound(tmp_path, monkeypatch, clock):
    calls = scripted(monkeypatch, *[completed(1, stderr="npm error code E404")] * 100)
    with pytest.raises(SystemExit) as stopped:
        bump.wait_for_npm(tmp_path, "1.1.0", wait=300, poll=10)
    assert "npm view still did not return it after 300 seconds" in str(stopped.value)
    assert len(calls) == 31 and clock.now == 300


def test_an_npm_error_other_than_not_found_stops_at_once(tmp_path, monkeypatch, clock):
    calls = scripted(monkeypatch, completed(1, stderr="npm error code EAI_AGAIN\nnpm error request to https://registry.npmjs.org failed"))
    with pytest.raises(SystemExit) as stopped:
        bump.wait_for_npm(tmp_path, "1.1.0", wait=300, poll=10)
    assert "EAI_AGAIN" in str(stopped.value)
    assert len(calls) == 1 and clock.now == 0
