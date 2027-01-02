"""Every action a workflow runs from outside this repository is named by a full commit, never by a tag or a branch that its owner can move.

A moved tag would run new code with this repository's deploy rights on the next run, with no change here to review. A pin is the commit the tag named on the day
it was pinned, with the version in a trailing comment; raising it is a reviewed change. This repository's own reusable workflows are exempt: they change by its own merges.
"""
from __future__ import annotations

import re
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
PLACES_WORKFLOWS_ARE_KEPT = (".github", "infra/amplify-app-shell/examples")
OWN_REUSABLE_WORKFLOWS = "AnthusAI/Papyrus/.github/workflows/"
ACTION_USE = re.compile(r"^\s*(?:-\s*)?uses:\s*(?P<action>[^\s#@]+)@(?P<version>[^\s#]+)", re.MULTILINE)
FULL_COMMIT = re.compile(r"[0-9a-f]{40}")


def outside_actions_named_by_a_moving_version(root: Path = REPOSITORY_ROOT) -> list[str]:
    found = []
    for place in PLACES_WORKFLOWS_ARE_KEPT:
        for workflow in sorted((root / place).rglob("*.y*ml")):
            for use in ACTION_USE.finditer(workflow.read_text(encoding="utf-8")):
                action, version = use.group("action"), use.group("version")
                if action.startswith("./") or action.startswith(OWN_REUSABLE_WORKFLOWS) or FULL_COMMIT.fullmatch(version):
                    continue
                found.append(f"{workflow.relative_to(root)}: {action}@{version}")
    return found


def test_no_workflow_runs_an_outside_action_by_a_tag_or_a_branch():
    assert outside_actions_named_by_a_moving_version() == []


def test_the_check_finds_a_tag_and_a_branch_and_passes_a_commit_a_local_action_and_this_repositorys_own_workflows(tmp_path):
    workflows = tmp_path / ".github" / "workflows"
    workflows.mkdir(parents=True)
    (tmp_path / "infra" / "amplify-app-shell" / "examples").mkdir(parents=True)
    (workflows / "deploy.yml").write_text(
        "jobs:\n  build:\n    steps:\n"
        "      - uses: actions/checkout@v4\n"
        "      - uses: pypa/gh-action-pypi-publish@release/v1\n"
        "      - uses: actions/setup-node@49933ea5288caeca8642d1e84afbd3f7d6820020 # v4.4.0\n"
        "      - uses: ./.github/actions/node-deps\n"
        "  deploy:\n    uses: AnthusAI/Papyrus/.github/workflows/amplify-deploy.yml@main\n", encoding="utf-8")
    assert outside_actions_named_by_a_moving_version(tmp_path) == [
        ".github/workflows/deploy.yml: actions/checkout@v4", ".github/workflows/deploy.yml: pypa/gh-action-pypi-publish@release/v1"]
