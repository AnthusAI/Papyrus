"""Steps for site-build-registers-procedures.feature: the generated build spec and pyproject.toml are read as data."""
from pathlib import Path
import re
import tomllib

from behave import given, then

ROOT = Path(__file__).resolve().parents[2]


@given("the generated build spec and the package's extras")
def step_sources(context):
    context.build_spec = (ROOT / "infra/amplify-app-shell/lib/build-specs.ts").read_text()
    context.extras = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["optional-dependencies"]


def tactus_requirement(requirements):
    found = [r for r in requirements if re.match(r"tactus\b", r)]
    assert len(found) == 1, requirements
    return found[0]


@then("the build spec installs papyrus-newsroom with the markus extra")
def step_installs_markus(context):
    assert re.search(r'uv pip install [^`]*"papyrus-newsroom\[markus\]==', context.build_spec), "build spec install line changed"


@then("the markus extra requires tactus")
def step_markus_tactus(context):
    context.markus_tactus = tactus_requirement(context.extras["markus"])


@then("the newsroom extra requires the same tactus range")
def step_same_range(context):
    assert tactus_requirement(context.extras["newsroom"]) == context.markus_tactus
