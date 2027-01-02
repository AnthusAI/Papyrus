"""The web-monitors publication list ships inside the package, not in the repo's `config/` directory."""
import json
import shutil
import subprocess
import zipfile
from importlib import resources
from pathlib import Path

import pytest

RESOURCE = ("data", "web-monitors.json")


def test_publications_load_from_package_resource():
    document = json.loads(resources.files("papyrus_content").joinpath(*RESOURCE).read_text())
    from papyrus_content import monitoring_web_publications as module

    assert tuple(document["sharedCyclotron"]) == module.SHARED_CYCLOTRON
    assert module.SHARED_CYCLOTRON


def test_built_wheel_contains_web_monitors(tmp_path):
    root = Path(__file__).resolve().parents[2]
    if not (root / "pyproject.toml").exists():
        pytest.skip("not a source checkout")
    poetry = shutil.which("poetry")
    if not poetry:
        pytest.skip("poetry is not installed")
    subprocess.run([poetry, "build", "-f", "wheel", "-o", str(tmp_path)], cwd=root, check=True, capture_output=True)
    wheels = list(tmp_path.glob("*.whl"))
    assert "papyrus_content/data/web-monitors.json" in zipfile.ZipFile(wheels[0]).namelist()
