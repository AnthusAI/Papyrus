"""The illustration Tactus tools (features_backend/agents/illustration-tools.feature): the real tools over the real image handlers, with a fake provider and in-memory stores."""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path
from unittest import mock

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT / "procedures" / "newsroom" / "tests"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.agent_gate import run_context  # noqa: E402
from papyrus_content.agent_gate.story_write_gate import CONDUCT_LOG_KEY, StoryWriteRefused, refused_operations  # noqa: E402
from papyrus_content.images.apply import apply_handlers  # noqa: E402
from papyrus_content.images.candidates import InMemoryCandidateStore  # noqa: E402
from papyrus_content.images.generation import generation_handlers  # noqa: E402
from papyrus_content.images.generation_fakes import FakePlacer, FakeStoryVersions  # noqa: E402
from papyrus_content.images.handlers import HANDLERS  # noqa: E402
from papyrus_content.images.profile_handlers import with_client  # noqa: E402
from papyrus_newsroom import tactus_tools  # noqa: E402

TENANT = "alpha"
ALT = "A steel filing cabinet with a heavy padlock, alone in a bare grey room."


def _handlers(context):
    clock = lambda: "2026-11-10T12:00:00Z"  # noqa: E731
    backend = context.image_backends["ours"]
    if not hasattr(context, "candidate_store"):
        context.candidate_store, context.placer, context.stories = InMemoryCandidateStore(), FakePlacer(), FakeStoryVersions()
    return {**with_client(backend), **generation_handlers(backend, context.candidate_store, {"fake": context.provider}, now=clock),
            **apply_handlers(backend, context.candidate_store, context.placer, context.stories, now=clock)}


def _call(context, tool, **arguments):
    """Call a tool as the illustrate agent's procedure would, over the fake backend; a gate refusal or a refused picture is kept on the context."""
    if not hasattr(context, "picture_log"):
        context.picture_log = Path(tempfile.mkdtemp(prefix="picture-gate-")) / "refusals.jsonl"
    context.picture_refused, context.picture_error, context.picture_result = None, None, None
    environment = {**run_context.to_environment("run-1", "illustrate", context.policy.read(TENANT), None), CONDUCT_LOG_KEY: str(context.picture_log)}
    if not hasattr(context, "provider"):
        context.provider = mock.Mock(requests=[])
    with mock.patch.dict("os.environ", environment, clear=False), mock.patch.dict(HANDLERS, _handlers(context)), \
            mock.patch("papyrus_content.graphql_authoring.create_authoring_client", return_value=(context.image_backends["ours"], None)):
        try:
            context.picture_result = getattr(tactus_tools, tool)(**arguments)
        except StoryWriteRefused as refusal:
            context.picture_refused = refusal
        except ValueError as error:
            context.picture_error = str(error)


def _versions(context):
    return [row for row in context.image_backends["ours"].items if row.get("lineageId") == "story-1"]


@when('the illustrate agent reads the picture guidance for the Story "{story}"')
def reads_guidance(context, story):
    _call(context, "papyrus_story_picture_guidance", story=story)
    assert context.picture_refused is None and context.picture_error is None, (context.picture_refused, context.picture_error)


@then("the guidance names the image types the style allows")
def guidance_types(context):
    assert context.picture_result["style"]["availableTypes"], context.picture_result


@when('the illustrate agent generates a "{use}" picture of type "{image_type}" for the Story "{story}" with the brief "{brief}"')
def agent_generates(context, use, image_type, story, brief):
    context.versions_before = len(_versions(context))
    _call(context, "papyrus_generate_story_picture", story=story, brief=brief, author_label="Illustrator", image_type=image_type, use=use)
    if context.picture_result and not context.picture_result.get("wouldDo"):
        context.generated_id = context.picture_result["candidates"][0]["id"]


@when('the illustrate agent chooses the generated picture as the cover with the alt text "{alt}"')
def agent_chooses_generated(context, alt):
    _call(context, "papyrus_choose_story_picture", story="story-1", alt=alt, author_label="Illustrator", candidate=context.generated_id)
    assert context.picture_refused is None and context.picture_error is None, (context.picture_refused, context.picture_error)


@when('the illustrate agent chooses the stock picture at "{url}" credited to "{credit}" with no licence')
def agent_chooses_no_licence(context, url, credit):
    context.versions_before = len(_versions(context))
    _call(context, "papyrus_choose_story_picture", story="story-1", alt=ALT, author_label="Illustrator", image_url=url, credit=credit)


@when('the illustrate agent chooses the stock picture at "{url}" with a licence and no credit')
def agent_chooses_no_credit(context, url):
    _call(context, "papyrus_choose_story_picture", story="story-1", alt=ALT, author_label="Illustrator", image_url=url, licence="CC BY 4.0")


@when('the illustrate agent chooses the stock picture at "{url}" credited to "{credit}" with the licence "{licence}"')
def agent_chooses_stock(context, url, credit, licence):
    _call(context, "papyrus_choose_story_picture", story="story-1", alt=ALT, author_label="Illustrator", image_url=url, credit=credit, licence=licence)


@then("the Story got a cover and a new version")
def story_has_cover(context):
    saved = context.stories.saved
    assert len(saved) == 1 and saved[0]["frontMatterYaml"].startswith("image: assets/4f099da1/"), saved
    assert "published" not in str(saved[0]).lower()
    assert context.picture_result["savedVersion"]["versionNumber"] == 2, context.picture_result


@then("the cover is unreviewed")
def cover_unreviewed(context):
    assert context.picture_result["reviewStatus"] == "unreviewed", context.picture_result


@then("the choice is refused because it has no {what}")
def choice_refused(context, what):
    assert context.picture_error and what in context.picture_error and "Nothing was changed" in context.picture_error, context.picture_error


@then("the Story has no new version")
def no_new_version(context):
    assert len(_versions(context)) == getattr(context, "versions_before", len(_versions(context))), _versions(context)
    assert not getattr(context, "stories", None) or not context.stories.saved


@then('the picture tool call is refused by the gate with the answer "{word}"')
def picture_refused(context, word):
    assert context.picture_refused is not None, "the tool was not refused"
    assert json.loads(context.picture_log.read_text().splitlines()[-1])["answer"]["answer"] == word


@then("the picture tool answers that the call was recorded as what the run would do and nothing was done")
def picture_would_do(context):
    assert context.picture_refused is None and context.picture_error is None, (context.picture_refused, context.picture_error)
    assert context.picture_result["wouldDo"] is True and context.picture_result["written"] is False, context.picture_result


@then('the run\'s picture gate refusals name "{operation}"')
def picture_refusals_name(context, operation):
    assert operation in refused_operations(context.picture_log)


@then("the run's picture gate refusals name nothing")
def picture_refusals_nothing(context):
    assert not hasattr(context, "picture_log") or refused_operations(context.picture_log) == []


@given('the publication\'s image guidelines say pictures are reviewed "{setting}"')
def review_setting(context, setting):
    from papyrus_content.images.profile_store import read_current_profile

    backend = context.image_backends["ours"]
    document, _, _ = read_current_profile(backend, backend.document_files)
    backend.save_profile_version({**document, "imageReview": setting}, by="admin-account", reason="Set the review setting.")


@then("the result says the site reviews after the fact and the cover does not hold the Story back")
def result_after_the_fact(context):
    assert context.picture_result["imageReview"] == "after_the_fact" and context.picture_result["publishBlocked"] is False, context.picture_result


@then("the result says the site reviews before publishing and the cover is a draft")
def result_before_publish(context):
    assert context.picture_result["imageReview"] == "before_publish" and context.picture_result["publishBlocked"] is True, context.picture_result


def _publish_check(context):
    from papyrus_content.publishing import PublishError, _require_agent_pictures_reviewed

    try:
        _require_agent_pictures_reviewed(context.stories.saved[0]["rows"])
    except PublishError as error:
        return error
    return None


@then("publishing the Story is not held by the cover")
def publish_not_held(context):
    assert _publish_check(context) is None


@then("publishing the Story is held by the cover")
def publish_held(context):
    error = _publish_check(context)
    assert error is not None and error.code == "picture-unreviewed", error
