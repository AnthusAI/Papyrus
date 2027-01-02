"""What the deployed notifications functions run on: the packages the bundle installs (``amplify/plugins/notifications/function/requirements.txt``), not the development environment's."""

from __future__ import annotations

import re
import subprocess
import sys
import tomllib
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[3]
BUNDLE_REQUIREMENTS = REPOSITORY / "amplify" / "plugins" / "notifications" / "function" / "requirements.txt"
CADUCUS_PIN = re.compile(r"caducus(?:\[[a-z,-]+\])?\s*==\s*([0-9][0-9A-Za-z.]*)")
FILES_THAT_PIN_CADUCUS = (
    "amplify/plugins/notifications/function/requirements.txt",
    "amplify/functions/announcements/requirements.txt",
    "amplify/functions/shared/caducus-requirement.ts",
    "infra/procedures/Dockerfile",
)


def locked_caducus_version() -> str:
    lock = tomllib.loads((REPOSITORY / "poetry.lock").read_text())
    return next(package["version"] for package in lock["package"] if package["name"] == "caducus")


def test_every_caducus_pin_in_the_repository_is_the_version_the_lock_file_holds():
    locked = locked_caducus_version()
    found = {name: CADUCUS_PIN.findall((REPOSITORY / name).read_text()) for name in FILES_THAT_PIN_CADUCUS}
    pyproject = tomllib.loads((REPOSITORY / "pyproject.toml").read_text())
    found["pyproject.toml"] = [str(pyproject["tool"]["poetry"]["group"]["dev"]["dependencies"]["caducus"]["version"]).removeprefix("==")]
    assert all(versions for versions in found.values()), f"a file that should pin Caducus does not: {found}"
    assert {name: versions for name, versions in found.items() if set(versions) != {locked}} == {}, f"the lock file holds Caducus {locked}"


def test_every_notifications_handler_imports_in_an_environment_built_from_the_bundles_own_requirements(tmp_path):
    environment = tmp_path / "bundle"
    subprocess.run([sys.executable, "-m", "venv", str(environment)], check=True)
    python = environment / "bin" / "python"
    subprocess.run([str(python), "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "-r", str(BUNDLE_REQUIREMENTS)], check=True, timeout=600)
    handlers = "x", "linkedin", "email", "router", "broadcast", "flush", "ses_events", "pause"
    code = "import papyrus_content.notifications.handler as handler; missing = [name for name in %r if not callable(getattr(handler, name))]; assert not missing, missing" % (handlers,)
    run = subprocess.run([str(python), "-s", "-c", code], cwd=tmp_path, env={"PYTHONPATH": str(REPOSITORY / "src"), "PATH": "/usr/bin:/bin"}, capture_output=True, text=True)
    assert run.returncode == 0, run.stderr[-2000:]
