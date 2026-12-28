"""Fixed tasks for a publication checkout's build, run with python -m papyrus.site_build."""
from __future__ import annotations

import argparse
import os
from dataclasses import dataclass, replace

from papyrus_content import actor_identity, story_provenance
from papyrus_content.user_auth_mode import LANE_VARIABLE


@dataclass(frozen=True)
class Task:
    path: tuple[str, ...]
    values: tuple[str, ...] = ()
    switches: tuple[str, ...] = ()
    leading: tuple[str, ...] = ()
    directory: bool = False
    function: str = ""


# Keep both the operations and their options explicit. For example, the fixture
# task can only read a local source and write a local output directory.
TASKS = {
    "project-fixture": Task(("system", "pages", "project"), ("from-dir", "static-dir", "knowledge-dir", "out"), leading=("--all",)),
    "seed-required": Task(("procedures", "seed-required"), function="newsroom_commands:newsroom_seed_required_procedures"),
    "apply-definitions": Task(("procedures", "apply-definitions")),
    "sync-schedules": Task(("procedures", "sync-schedules"), ("brand",)),
    "write-listeners": Task(("procedures", "write-listeners")),
    "publish-design-system": Task(("figures", "publish-design-system"), ("reason", "author-label"), directory=True),
    "export-published": Task(("system", "content", "export-published"), ("out",), ("drafts", "clean"), function="system_cli:content_export_published"),
    "upload-preview": Task(("system", "deployments", "upload-preview"), ("dir", "prefix")),
}


def _value(word: str) -> str:
    if not word.strip() or word.startswith("-"):
        raise argparse.ArgumentTypeError("expected a value, not an option")
    return word


def _run(task: Task, words: list[str], lane: str) -> int:
    from papyrus.cli import _consume_cross_root_override, _enforce_root_guard
    from papyrus_content.command_registry import BY_PATH
    from papyrus_content.grammar_cli import _call_function

    overridden, _ = _consume_cross_root_override([])
    if not overridden:
        _enforce_root_guard([*task.path, *words])
    # CI markers and pipes are routine for builds. A model runtime invoking one
    # of these tasks still supplies its actual session provenance.
    model_runtime = any(
        os.environ.get(key) for key in actor_identity.AGENT_RUNTIME_MARKERS if key not in {"CI", "GITHUB_ACTIONS"}
    )
    explicit_agent = os.environ.get(actor_identity.ACTOR_KIND_VARIABLE, "").strip().lower() == actor_identity.AGENT
    actor = None
    if model_runtime or explicit_agent or story_provenance.DECLARATION_ENV in os.environ:
        actor = story_provenance.cli_declaration()
    previous = os.environ.get(LANE_VARIABLE)
    if lane == "iam" and previous and previous.strip().lower() != "iam":
        raise ValueError(f"The site build requires its own IAM role. Remove the conflicting {LANE_VARIABLE} setting.")
    os.environ[LANE_VARIABLE] = lane
    try:
        with story_provenance.editing_as(actor):
            verb = BY_PATH[task.path]
            return _call_function(replace(verb, cli_function=task.function) if task.function else verb, words)
    finally:
        if previous is None:
            os.environ.pop(LANE_VARIABLE, None)
        else:
            os.environ[LANE_VARIABLE] = previous


def main(argv: list[str] | None = None) -> int:
    from papyrus_content.operator_errors import run_with_operator_error_handling

    parser = argparse.ArgumentParser(prog="python -m papyrus.site_build", description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="name", required=True)
    for name, task in TASKS.items():
        command = commands.add_parser(name, allow_abbrev=False)
        if task.directory:
            command.add_argument("directory", type=_value)
        for key in task.values:
            command.add_argument("--" + key, required=True, type=_value)
        for key in task.switches:
            command.add_argument("--" + key, action="store_true")
        if name == "export-published":
            command.add_argument("--auth", choices=("guest", "iam"), default="iam")
    options = parser.parse_args(argv)
    task = TASKS[options.name]
    words = list(task.leading)
    if task.directory:
        words.append(options.directory)
    for key in task.values:
        words.extend(["--" + key, getattr(options, key.replace("-", "_"))])
    words.extend("--" + key for key in task.switches if getattr(options, key))
    lane = getattr(options, "auth", "iam")
    if options.name == "export-published" and lane == "guest":
        if options.drafts:
            parser.error("a guest export can only read published stories")
        words.extend(["--auth", "guest"])
    return run_with_operator_error_handling(lambda: _run(task, words, lane))


if __name__ == "__main__":
    raise SystemExit(main())
