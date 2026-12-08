"""Exercise both deployed rating handlers offline, then project their real event rows."""
import json
import os
from pathlib import Path
import subprocess

from behave import given, then


@given("a published story receives rating changes through the newsroom and protected rating actions")
def receive_ratings(context):
    root = Path(__file__).resolve().parents[2]
    response = subprocess.run(
        ["node", "--import", "tsx", "scripts/test-story-stars-api.ts"], cwd=root, check=True,
        env={**os.environ, "PAPYRUS_SHOW_RATING_HISTORY": "1"}, capture_output=True, text=True,
    )
    events = json.loads(next(line for line in response.stdout.splitlines() if line.startswith("{")))
    context.protected_ratings = events["protectedHistory"]
    context.spime_rows = [entry for entry in events["history"] if entry["storyKey"] == '[null,"story"]']


@then("the private story history retains the old and new rating including the clearing editor")
def private_ratings(context):
    assert any(row["provenance"].get("agentProduct") == "Claude"
               and row["provenance"].get("onBehalfOfSub") == "fixture-editor" for row in context.protected_ratings)
    events = context.spime_rows
    assert [(event["before"]["stars"], event["after"]["stars"]) for event in events[:5]] == [
        (None, 4), (4, 2), (2, None), (None, 3), (3, 2)
    ]
    assert all(row["visibility"] == "private" and row["versionId"] == "story-v2" for row in events)
    assert events[2]["before"]["actor"] and events[2]["after"]["actor"] is None
    assert events[2]["provenance"]["actorSub"] == "fixture-editor"
    assert sum(row["operationId"] == "stable-rating-request" for row in events) == 1


@then("private rating actors and values stay off the published page")
def public_rating_privacy(context):
    assert "fixture-editor" not in context.public_html
    assert "fixture@example.test" not in context.public_html
    assert not context.spime_page.xpath('//*[@id="spime-stable-rating-request"]')
