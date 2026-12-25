"""A Concept over the connector (features_backend/knowledge/concept-management-connector.feature).

Each step runs the named test of ``src/papyrus_content/concept_connector_test.py``, which drives the real handlers and the real page, tag and checklist code against
a stand-in for the site. No network, login or AWS."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from behave import then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
TEST_FILE = "src/papyrus_content/concept_connector_test.py"


def holds(name: str) -> None:
    done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-k", name, TEST_FILE], cwd=REPO_ROOT, capture_output=True, text=True, timeout=240,
                          env={**os.environ, "PYTHONPATH": f"{REPO_ROOT / 'src'}:{REPO_ROOT}"})
    assert done.returncode == 0 and " passed" in done.stdout, done.stdout + done.stderr


def when_then(when_text: str, then_text: str, name: str, also: tuple[str, ...] = ()) -> None:
    @when(when_text)
    def _when(context):
        context.behaviour = name

    for text in (then_text, *also):
        then(text)(lambda context: holds(context.behaviour))


when_then('an agent signed in as an editor creates the Concept "Post-quantum cryptography" over the connector',
          "the site made an accepted Concept with its other names and its description, with the words recorded as the agent's", "an_agent_editor_session_creates_a_concept",
          ("creating it again finds the same Concept and makes no second one",))
when_then("an agent signed in as an editor creates a person Concept over the connector", "the site's operation made it with the operator command's checks, and no editor Concept was made for it", "an_agent_creates_a_person or sites_operation_creates_any_kind")
when_then("an agent signed in as an editor creates a person Concept giving only its name and kind", "the site was sent no empty argument and its own check accepts what was sent", "a_kind_alone_sends_no_empty_arguments")
when_then("an agent signed in as an editor creates a Concept whose alias another Concept holds", "the creation is refused in words and nothing is written", "cannot_take_an_alias")
when_then("a reader and a session with no rights try to create a Concept", "both are refused and the site was sent nothing", "a_reader_and_a_session_with_no_rights")
when_then("an agent signed in as an editor sets one Concept to have a page and another to have none",
          "the page of the first is published and the decision is recorded, and nothing is published for the second", "set_page_yes_records")
when_then("an agent signed in as an editor describes a Concept and accepts its description", "the description is recorded as the agent's", "an_agent_describes_and_accepts")
when_then("an agent tags a Story with a Concept that has no page", "the page was published with its review stamp and the tag shows on the live page", "a_tag_of_a_concept_with_no_page_publishes")
when_then("an agent tags a Story with a Concept an editor set to have no page", "no page was published and the answer says the tag will not show on the live Story page", "an_explicit_no_page")
when_then("an agent tags a Story again with a Concept whose tag exists but has no page", "the page was published for the existing tag", "tagging_again_gives")
when_then("the concepts step is closed on a Story whose tags have no page, and then on one whose tag shows",
          "the first is refused naming the tags that will not show and the command that fixes each, and the second is accepted", "the_concepts_step_is_done_only")
when_then("the Stories of a site are read for the Concepts they are about",
          "a tag shows only with a published page, for every kind of Concept, and the page flag never disagrees with the Story page", "story_page_shows_a_tag_of_any_kind")
