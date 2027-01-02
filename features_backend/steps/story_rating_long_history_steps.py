"""The long-history rating cases run in scripts/test-story-stars-api.ts, which fails if any of them breaks."""
import subprocess
from pathlib import Path

from behave import given, then, when


@given("a Story of 30 versions whose history is read in pages of 7")
def long_story(context):
    context.root = Path(__file__).resolve().parents[2]


@when("an agent rates it with the current version and revision")
@when("an agent rates it with an older version or an older revision")
@when("an editor rates an early version of it")
def run_script(context):
    context.result = subprocess.run(["node", "--import", "tsx", "scripts/test-story-stars-api.ts"], cwd=context.root, capture_output=True, text=True)


@then("the rating is stored")
@then("the rating is refused as stale_revision and nothing is stored")
@then("the rating lands on the current version")
def passed(context):
    assert context.result.returncode == 0, context.result.stderr[-2000:]
