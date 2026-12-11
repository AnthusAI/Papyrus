"""A Story saved with a newsroom section's whole id lists in that section (features_backend/site/section-id-topic.feature)."""

from __future__ import annotations

import sys
from pathlib import Path

from behave import given, then

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.projection.standard.entries import local_section  # noqa: E402


@given('a Story saved in section "{whole_id}" and a Story saved in section "{slug}"')
def two_stories(context, whole_id: str, slug: str) -> None:
    context.stored_sections = [whole_id, slug]


@then('both Stories have the topic "{topic}"')
def both_topics(context, topic: str) -> None:
    assert [local_section(value) for value in context.stored_sections] == [topic, topic]
