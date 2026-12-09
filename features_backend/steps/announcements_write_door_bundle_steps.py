"""The announcements write door on the image service function's own modules (features_backend/announcements/announcements-write-door-bundle.feature).

The probe is the one the pytest holds (``papyrus_content/announcements/write_door_bundle_test.py``): a process that fails an import of any module the function does not carry."""
from __future__ import annotations

import sys
from pathlib import Path

from behave import then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.announcements import write_door_bundle_test as probe  # noqa: E402


@when("the door runs each of its operations as {caller} with only the modules the image service function carries")
def run_operations(context, caller):
    context.door_answers = probe.run_door_operations(caller)


@then("no operation stops for a missing module")
def none_missing(context):
    missing = {operation: answer for operation, found in context.door_answers.items() for answer in found if "ModuleNotFoundError" in answer or "ImportError" in answer}
    assert not missing, missing
