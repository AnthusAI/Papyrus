#!/usr/bin/env python3
"""Start every command a knowledge run stage runs inside the real image, with no network and no AWS credentials, and say which ones the command line refuses.

    python3 infra/knowledge-run/check_image_startup.py <image reference or tag>

Nothing can be written: the container has no network, so a command that gets past the command line's own checks stops at its first call out.
A command passes when it fails for a reason other than the command line refusing it: no declared actor, not the operator lane, an unknown
command or flag. The command lines are the ones the image's own stage code runs: its test fixtures (papyrus_content/knowledge_cloud/testdata, read out of the
image) pin them, so the check never judges an image by a newer or older checkout's idea of its commands. The ten container commands are the stack's.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
COMMAND_LINE_ENVIRONMENT = REPOSITORY_ROOT / "infra" / "knowledge-run" / "command-line-environment.json"
STAGE_COMMAND_FIXTURE_NAMES = ("shipped_commands.json", "shipped_commands_monitor.json")
READ_FIXTURES_IN_IMAGE = (
    "import importlib.util, json, pathlib; "
    "root = pathlib.Path(importlib.util.find_spec('papyrus_content').origin).parent / 'knowledge_cloud' / 'testdata'; "
    "print(json.dumps({name: json.loads((root / name).read_text()) for name in %r}))"
)
STAGE_NAMES = ("corpus-sync", "topic-model", "typed-extraction", "publish-run", "ai-review", "publish-relations", "snapshot", "archive", "wiki-sync", "projection")
WORK_DIRECTORY_IN_CONTAINER = "/tmp/startup-check"
ENVIRONMENT_OF_A_STAGE_COMMAND = {"PAPYRUS_ALLOW_CROSS_ROOT": "1", "PAPYRUS_PROJECTION_LEASE_PURPOSE": "cloud-run projection", "AWS_EC2_METADATA_DISABLED": "true"}
REFUSAL_MARKERS = (
    "PAPYRUS_PROVENANCE",
    "is an operator command",
    "Unknown flag",
    "Unexpected argument",
    "Unknown command",
    "unknown command",
    "No such command",
    "Traceback (most recent call last)",
)
ACCEPTED_TRACEBACK_CAUSES = ("Could not connect", "Unable to locate credentials", "NoCredentialsError", "EndpointConnectionError", "Name or service not known", "Temporary failure in name resolution", "KNOWLEDGE_PUBLICATION", "amplify_outputs", "No such file or directory", "ConnectionError", "GraphQL endpoint")


def verdict_of(output: str) -> str | None:
    """None when the command line accepted the command; otherwise the first marker that shows it refused."""
    for marker in REFUSAL_MARKERS:
        if marker in output:
            if marker == "Traceback (most recent call last)" and any(cause in output for cause in ACCEPTED_TRACEBACK_CAUSES):
                continue
            return marker
    return None


def fixtures_of_the_image(image: str) -> dict[str, list[list[str]]]:
    result = subprocess.run(
        ["docker", "run", "--rm", "--platform", "linux/arm64", "--network", "none", image, "python", "-c", READ_FIXTURES_IN_IMAGE % (STAGE_COMMAND_FIXTURE_NAMES,)],
        capture_output=True, text=True, timeout=300, check=False,
    )
    if result.returncode != 0:
        raise SystemExit(f"could not read the stage command fixtures out of the image:\n{result.stdout}{result.stderr}")
    return json.loads(result.stdout.strip().splitlines()[-1])


def commands_of_every_stage(fixtures: dict[str, list[list[str]]]) -> list[list[str]]:
    commands = [["papyrus", "knowledge", "runs", "run-cloud-stage", "--stage", name] for name in STAGE_NAMES]
    seen: set[str] = set()
    for calls in fixtures.values():
        for call in calls:
            if call[0] != "papyrus":
                continue
            call = [word.replace("<work>", WORK_DIRECTORY_IN_CONTAINER) for word in call]
            key = json.dumps(call)
            if key not in seen:
                seen.add(key)
                commands.append(call)
    return commands


def start_in_image(image: str, command: list[str]) -> str:
    environment = {**json.loads(COMMAND_LINE_ENVIRONMENT.read_text()), **ENVIRONMENT_OF_A_STAGE_COMMAND}
    flags = [argument for name, value in environment.items() for argument in ("-e", f"{name}={value}")]
    result = subprocess.run(
        ["docker", "run", "--rm", "--platform", "linux/arm64", "--network", "none", *flags, image, *command],
        capture_output=True, text=True, timeout=300, check=False,
    )
    return result.stdout + result.stderr


def main(arguments: list[str]) -> int:
    if len(arguments) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    image = arguments[0]
    refused = 0
    commands = commands_of_every_stage(fixtures_of_the_image(image))
    for command in commands:
        reason = verdict_of(start_in_image(image, command))
        shown = " ".join(command[1:5])
        print(f"{'REFUSED' if reason else 'started'}  {shown}" + (f"  ({reason})" if reason else ""))
        refused += 1 if reason else 0
    print(f"{refused} of {len(commands)} commands refused at startup")
    return 1 if refused else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
