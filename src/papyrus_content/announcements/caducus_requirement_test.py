"""The function that serves ``announcementsXStatus`` reports what the Caducus installed in it can send, so it has to carry the sender's own Caducus (PPY-dc0ae8).
Before this the status came from the announcements function, which carried none, and said threads were unsupported while Caducus 0.7.0 ran in the notifications functions."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PIN = re.search(r'CADUCUS_REQUIREMENT = "([^"]+)"', (ROOT / "amplify/functions/shared/caducus-requirement.ts").read_text()).group(1)


def _lines(path: str) -> list[str]:
    return [line.strip() for line in (ROOT / path).read_text().splitlines() if line.strip()]


def test_the_pin_is_a_release_not_a_range():
    assert re.fullmatch(r"caducus(\[[a-z]+\])?==\d+\.\d+\.\d+", PIN), PIN


def test_the_announcements_function_carries_the_notifications_functions_pin():
    assert PIN in _lines("amplify/functions/announcements/requirements.txt")
    assert PIN in _lines("amplify/plugins/notifications/function/requirements.txt")


def test_the_announcements_bundle_installs_that_file_in_checkout_and_package_mode():
    resource = (ROOT / "amplify/functions/announcements/resource.ts").read_text()
    assert 'from "../shared/caducus-requirement"' in resource and "announcementsRequirements = [CADUCUS_REQUIREMENT]" in resource
    assert "requirements: announcementsRequirements" in resource and "checkoutExtras: installCheckoutRequirements" in resource   # package mode and checkout mode
    assert "pip install -r amplify/functions/announcements/requirements.txt" in resource                                           # the Docker bundle


def test_the_plugin_has_no_pin_of_its_own():
    plugin = (ROOT / "amplify/plugins/notifications/papyrus.plugin.ts").read_text()
    assert "export const CADUCUS_REQUIREMENT" not in plugin and "caducus-requirement" in plugin
