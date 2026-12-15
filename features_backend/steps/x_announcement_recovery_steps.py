"""Steps of x-announcement-recovery.feature: what makes an X announcement that did not go be looked at again (PPY-announce-recovery)."""
from __future__ import annotations

import sys
from pathlib import Path

from behave import then, when

for entry in (Path(__file__).resolve().parents[2] / "src", Path(__file__).resolve().parent):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.announcements import check_revision  # noqa: E402

from announcements_steps import wake  # noqa: E402


@when("the checks are fixed and the announce agent wakes for the Article")
def _checks_fixed(context):
    original = check_revision.current
    check_revision.current = lambda: "a-fixed-version"
    context.add_cleanup(lambda: setattr(check_revision, "current", original))
    wake(context)


@then("the wake asks to be woken again")
def _asks_again(context):
    assert context.considered.address_unknown, context.considered
    assert context.last.address_unknown and context.last.declaration() == {"run_outcome": "acted", "run_outcome_reason": "x_address_unknown"}, context.last
