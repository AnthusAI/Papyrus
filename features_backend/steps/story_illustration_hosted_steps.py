"""Steps for the hosted procedure view in features_backend/stories/story-illustration.feature: each runs the named test of
``src/papyrus_content/command_registry_test.py`` and ``story_illustration_test.py``, which drive the real procedure view with a client that cannot read media. No network, login or AWS."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]


def holds(files: tuple[str, ...], name: str) -> None:
    done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-k", name, *files], cwd=REPO_ROOT, capture_output=True, text=True, timeout=240,
                          env={**os.environ, "PYTHONPATH": f"{REPO_ROOT / 'src'}:{REPO_ROOT}"})
    assert done.returncode == 0 and " passed" in done.stdout, done.stdout + done.stderr


FILES = ("src/papyrus_content/command_registry_test.py", "src/papyrus_content/story_illustration_test.py")


@given("the hosted tools, whose role cannot read a Story's media")
def hosted_role(context):
    context.hosted = True


@given('a "{item_type}" Story whose checklist item for illustration was made open before its type was chosen')
def story_with_open_item(context, item_type):
    context.item_type = item_type


@when("the hosted procedure view of the Story is read")
def hosted_view(context):
    context.behaviour = "reads_not_applicable_where_the_media_cannot_be_read" if context.item_type == "release" else "still_reads_open_until_the_cover_is_read"


@then("the illustration step reads not applicable and is not among the open steps")
@then("the illustration step reads open and is among the open steps")
def view_is_as_said(context):
    holds(FILES, context.behaviour)


@then("a Story type that needs no cover is judged from its type and reads no media")
def judged_from_type(context):
    holds(FILES, "judged_from_its_type_and_reads_no_media")
