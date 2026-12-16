"""Steps for features_backend/stories/image-apply-signed-in.feature.

The site is ``PictureSite``: the data API, the storage and the image function together. The hosted side goes through the tools function's handler (``call_unified_tool``
underneath) and the command line through ``grammar_cli.run``, each with the person's own session; ``images apply`` reaches the image function through the site's ``imageWrite``
mutation, which runs the function with its own rights over a DynamoDB transaction that checks the real conditions. Nothing here calls a handler directly, except to bring a candidate in
as the earlier story of this series does (the Given steps).
"""
from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import os
import re
import shlex
import subprocess
import tempfile
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

import yaml
from behave import given, then, when
from PIL import Image

from features_backend.fixtures.picture_site import STAMP, PictureSite
from features_backend.fixtures.tool_session import AGENT, PERSON, connection_arguments
from papyrus_content import grammar_cli, user_auth_mode
from papyrus_content.images.candidate_store import ItemCandidateStore
from papyrus_content.images.handlers import Caller
from papyrus_content.images.profile_fakes import profile_copy
from papyrus_content.images.uploads import PictureUploads

ROOT = Path(__file__).resolve().parents[2]
HOSTED_ENVIRONMENT = {"PAPYRUS_GRAPHQL_ENDPOINT": "https://example.org/graphql", "PAPYRUS_SITE_HOST": "news.example"}
ME = "Edie Editor"
ALT = "A budget chart"


def picture(seed: int, width: int = 160, height: int = 90) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), (30 + seed, 60, 90)).save(buffer, "PNG")
    return buffer.getvalue()


def build_world(context, *, profile=None):
    directory = tempfile.TemporaryDirectory()
    context.add_cleanup(directory.cleanup)
    world = type("World", (), {})()
    world.directory = Path(directory.name)
    world.backend = PictureSite("ours", profile=profile or profile_copy(), tenant_id="ours")
    world.store = ItemCandidateStore(world.backend, world.backend.document_files, now=lambda: STAMP)
    world.candidates, world.files, world.answer, world.status, world.out, world.err, world.handler = {}, {}, None, None, "", "", None
    world.backend.seed_story("story-1")
    return world


def main_world(context):
    if getattr(context, "apply_world", None) is None:
        context.apply_world = build_world(context)
        environment = {key: value for key, value in os.environ.items() if not key.startswith(("PAPYRUS_", "AWS_"))}
        environment["PAPYRUS_PROVENANCE"] = json.dumps(PERSON)
        for patcher in (patch.dict(os.environ, environment, clear=True), patch.object(user_auth_mode, "iam_requested", lambda: False)):
            patcher.start()
            context.add_cleanup(patcher.stop)
    return context.apply_world


def hosted_module():
    spec = importlib.util.spec_from_file_location("papyrus_mcp_handler_apply", ROOT / "amplify/functions/mcp-tools/handler.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def ask(context, world, command, *, kind="staff", tool="papyrus_write", actor=AGENT):
    if world.handler is None:
        saved = {key: os.environ.get(key) for key in (*HOSTED_ENVIRONMENT, "PAPYRUS_TENANT_ID", "PAPYRUS_SINGLE_PUBLICATION_BACKEND")}
        for key in saved:
            os.environ.pop(key, None)
        os.environ.update(HOSTED_ENVIRONMENT)
        context.add_cleanup(lambda: [os.environ.pop(key, None) if value is None else os.environ.__setitem__(key, value) for key, value in saved.items()])
        world.handler = hosted_module()
        world.handler.UserPoolClient = lambda endpoint, token, tenant: world.backend
    world.backend.lane = "mcp"
    principal = {"kind": kind, "subject": "cli", "idToken": "token"} if kind == "staff" else {"kind": kind, "siteSubject": "ss1_" + "A" * 43}
    result = world.handler.handler({"operation": "call", "principal": principal, "name": tool, "arguments": connection_arguments({"command": command}, actor)}, None)
    world.answer = result["structuredContent"]
    return world.answer


def run_cli(world, line):
    world.backend.lane = "cli"
    out, err = io.StringIO(), io.StringIO()
    here = os.getcwd()
    os.chdir(world.directory)
    try:
        with redirect_stderr(err):
            world.status = grammar_cli.run([*shlex.split(line)[1:], "--json"], client=world.backend, out=out, err=err)
    finally:
        os.chdir(here)
    world.out, world.err = out.getvalue(), err.getvalue()
    try:
        world.answer = json.loads(world.out)
    except ValueError:
        world.answer = {"ok": False, "error": {"message": world.err}}
    return world.answer


def expand(world, line):
    line = line.replace("--version-id V", f"--version-id {world.backend.current('story-1')['id']}")
    for alias, candidate_id in world.candidates.items():
        line = re.sub(rf"(?<![\w-]){re.escape(alias)}(?![\w-])", candidate_id, line)
    return line


def bring_in(world, alias, *, name="cover.png", dark_name="cover.dark.png", seed=1, dark=True, **credit):
    data, dark_data = picture(seed), picture(seed + 8)
    uploads = PictureUploads(world.backend, world.store, guideline_files=world.backend.document_files, now=lambda: STAMP)
    me = Caller(kind="person", subject=ME, through="mcp")

    def slot(file_name, content):
        answer = uploads.upload_create({"target": {"kind": "story", "lineageId": "story-1"}, "filename": file_name, "mediaType": "image/png", "byteSize": len(content),
                                        "sha256": hashlib.sha256(content).hexdigest()}, me).result
        world.backend.put(answer["uploadUrl"], content, answer["requiredHeaders"])
        return answer["uploadId"]
    arguments = {"target": {"kind": "story", "lineageId": "story-1"}, "imageType": "cover-illustration", "upload": slot(name, data), **credit}
    if dark:
        arguments["darkUpload"] = slot(dark_name, dark_data)
    world.candidates[alias] = uploads.candidate_add(arguments, me).result["candidateId"]
    world.files[alias] = (data, dark_data if dark else None)


def front_matter_of(row):
    metadata = json.loads(row["metadata"]) if isinstance(row["metadata"], str) else row["metadata"]
    return yaml.safe_load(metadata["frontMatterYaml"]) or {}


def rows_of(world, version):
    return [row for row in world.backend.media_assets if row["itemId"] == version["id"]]


def metadata_of(row):
    return json.loads(row["metadata"]) if isinstance(row["metadata"], str) else row["metadata"]


def light_row(world, version):
    return next(row for row in rows_of(world, version) if metadata_of(row).get("pictureRole") == "light")


def versions(world, lineage="story-1"):
    return sorted((row for row in world.backend.items if row.get("lineageId") == lineage), key=lambda row: int(row["versionNumber"]))


@given("I am signed in as an editor of the site holding no AWS credentials")
def signed_in(context):
    main_world(context)
    assert not [key for key in os.environ if key.startswith("AWS_")], "the specs run with no AWS credentials in the environment"


@given("the site signs the command line and the console in with the same client as the web")
def shared_client(context):
    main_world(context).backend.shared_client = True


@given('a Story "{lineage}" with no cover')
def story_without_cover(context, lineage):
    world = main_world(context)
    assert lineage == "story-1" and "image" not in front_matter_of(world.backend.current(lineage))


@given('a candidate "{alias}" with a dark twin, brought in by upload and marked ours')
def candidate_with_twin(context, alias):
    bring_in(main_world(context), alias, ours=True)


@given('a candidate "{alias}" with a dark twin of another picture, brought in by upload and marked ours')
def second_candidate(context, alias):
    bring_in(main_world(context), alias, name="second.png", dark_name="second.dark.png", seed=2, ours=True)


@given('a candidate "{alias}" named "{name}" with other content, brought in by upload and marked ours')
def same_name_other_content(context, alias, name):
    bring_in(main_world(context), alias, name=name, dark_name="cover.dark.png", seed=3, ours=True)


@given('a candidate "{alias}" brought in with the credit "{credit}" and the source "{source}"')
def credited_candidate(context, alias, credit, source):
    bring_in(main_world(context), alias, name="photo.png", dark=False, seed=4, credit=credit, licence="CC BY 4.0", sourceUrl=source)


@given('a candidate "{alias}" brought in by upload with no credit, as a candidate row made before credits were required')
def uncredited_candidate(context, alias):
    world = main_world(context)
    bring_in(world, alias, name="orphan.png", dark=False, seed=5, ours=True)
    candidate = world.store.get_candidate(world.candidates[alias])
    world.store.save_candidate({**candidate, "provenance": {**candidate["provenance"], "ours": False, "credit": None}})


@given("the site's design system requires a dark picture for every figure")
def requires_dark(context):
    started = patch("papyrus_content.story_illustration.read_policy", lambda client: {"requiredTypes": ["article"], "requireDark": True, "unreadable": False})
    started.start()
    context.add_cleanup(started.stop)


@given('a figure "{alias}" drawn with no dark twin')
def figure_without_dark(context, alias):
    world = main_world(context)
    data = picture(6)
    uploads = PictureUploads(world.backend, world.store, guideline_files=world.backend.document_files, now=lambda: STAMP)
    me = Caller(kind="person", subject=ME, through="mcp")
    slot = uploads.upload_create({"target": {"kind": "story", "lineageId": "story-1"}, "filename": "figure.png", "mediaType": "image/png", "byteSize": len(data),
                                  "sha256": hashlib.sha256(data).hexdigest()}, me).result
    world.backend.put(slot["uploadUrl"], data, slot["requiredHeaders"])
    arguments = {"target": {"kind": "story", "lineageId": "story-1"}, "imageType": "cover-diagram", "uploadIds": {"light": slot["uploadId"]},
                 "figure": {"audience": "Editors", "shows": "How a picture is applied.", "complements": "The paragraph on review."}}
    world.candidates[alias] = uploads.figure_add(arguments, me).result["candidateId"]


@given('the site\'s image review is "{setting}"')
def image_review(context, setting):
    world = main_world(context)
    document = profile_copy()
    document["imageReview"] = setting
    world.backend.save_profile_version(document, by="admin-account", reason="Review setting.")


@given('story-1 already has the cover "{alias}"')
def story_has_cover(context, alias):
    world = main_world(context)
    answer = ask(context, world, expand(world, f"images apply {alias} --story story-1 --use cover --version-id V --alt '{ALT}'"))
    assert answer["ok"], answer
    world.first_version = world.backend.current("story-1")


@given("another save lands after apply has read the Story")
def another_save_lands(context):
    world = main_world(context)

    def intervene():
        world.backend.dynamodb.intervene = None
        row = world.backend.current("story-1")
        row["updatedAt"] = "2026-12-11T19:00:00Z"
    world.backend.dynamodb.intervene = intervene


@when('I run "{line}" on the hosted tools')
def run_hosted(context, line):
    world = main_world(context)
    world.before = (len(world.backend.items), len(world.backend.media_assets), dict(world.backend.placer.objects))
    ask(context, world, expand(world, line))


@when('I run "{line}" with "papyrus"')
def run_cli_line(context, line):
    world = main_world(context)
    run_cli(world, "papyrus " + expand(world, line))


@when('I run the same apply with "papyrus"')
def run_same_with_cli(context):
    hosted = main_world(context)
    context.hosted_world = hosted
    context.apply_world = None
    cli = main_world(context)
    bring_in(cli, "c-1", ours=True)
    run_cli(cli, "papyrus images apply " + cli.candidates["c-1"] + f" --story story-1 --use cover --version-id {cli.backend.current('story-1')['id']} --alt '{ALT}'")


@when('I apply candidate "{alias}" as the cover')
def apply_as_cover(context, alias):
    world = main_world(context)
    ask(context, world, expand(world, f"images apply {alias} --story story-1 --use cover --version-id V --alt 'A second chart'"))
    assert world.answer["ok"], world.answer


@when('I apply "{alias}" with --use inline')
def apply_inline(context, alias):
    world = main_world(context)
    ask(context, world, expand(world, f"images apply {alias} --story story-1 --use inline --version-id V --alt 'A photograph of the vote'"))
    assert world.answer["ok"], world.answer


@when("an agent applies c-1")
def agent_applies(context):
    world = main_world(context)
    ask(context, world, expand(world, f"images apply c-1 --story story-1 --use cover --version-id V --alt '{ALT}'"))
    assert world.answer["ok"], world.answer


@when("I apply with a version id that is no longer current")
def apply_stale(context):
    world = main_world(context)
    world.before = (len(world.backend.items), len(world.backend.media_assets), dict(world.backend.placer.objects))
    ask(context, world, expand(world, f"images apply c-1 --story story-1 --use cover --version-id story-1-v0 --alt '{ALT}'"))


@when("I apply without --alt")
def apply_no_alt(context):
    world = main_world(context)
    world.before = (len(world.backend.items), len(world.backend.media_assets), dict(world.backend.placer.objects))
    ask(context, world, expand(world, "images apply c-1 --story story-1 --use cover --version-id V"))


@when('a reader signed in to the site runs "{line}" on the hosted tools')
def reader_runs(context, line):
    world = main_world(context)
    world.before = (len(world.backend.items), len(world.backend.media_assets), dict(world.backend.placer.objects))
    ask(context, world, expand(world, line), kind="reader")


@when('I run "images unapply" for that picture')
def run_unapply(context):
    world = main_world(context)
    asset = light_row(world, world.backend.current("story-1"))
    ask(context, world, expand(world, f"images unapply --story story-1 --media-asset {asset['id']} --reason 'Wrong picture' --version-id V"))
    assert world.answer["ok"], world.answer


@when("I run the apply again with the current version id")
def apply_again(context):
    world = main_world(context)
    ask(context, world, expand(world, f"images apply c-1 --story story-1 --use cover --version-id V --alt '{ALT}'"))
    assert world.answer["ok"], world.answer


@then("story-1 has a new draft version whose front matter names the stored cover and its dark picture")
def new_draft_with_cover(context):
    world = main_world(context)
    assert world.answer["ok"], world.answer
    new = world.backend.current("story-1")
    front = front_matter_of(new)
    assert new["versionNumber"] == 2 and new["status"] == "draft", new
    assert front["image"] == "assets/4f099da1/cover.png" and front["imageDark"] == "assets/4f099da1/cover.dark.png" and front["imageAlt"] == ALT, front
    assert front["coverImage"]["srcPath"] == front["image"] and front["coverImage"]["origin"] == "upload", front["coverImage"]
    assert new["bodyMarkus"].startswith('::image{src="assets/4f099da1/cover.png" srcDark="assets/4f099da1/cover.dark.png" alt="A budget chart"}'), new["bodyMarkus"]


@then('the files are at "{prefix}" and the version has a MediaAsset row for each')
def files_and_rows(context, prefix):
    world = main_world(context)
    objects = world.backend.placer.objects
    assert sorted(objects) == [prefix + "cover.dark.png", prefix + "cover.png"], sorted(objects)
    light, dark = world.files["c-1"]
    assert objects[prefix + "cover.png"][0] == light and objects[prefix + "cover.dark.png"][0] == dark
    rows = rows_of(world, world.backend.current("story-1"))
    assert sorted(row["storagePath"] for row in rows) == sorted(objects), rows
    assert sorted(metadata_of(row)["srcPath"] for row in rows) == ["assets/4f099da1/cover.dark.png", "assets/4f099da1/cover.png"]
    assert {metadata_of(row)["pictureRole"] for row in rows} == {"light", "dark"} and all(row["alt"] == ALT for row in rows)


@then('the row records origin "{origin}", me and "{through}"')
def row_provenance(context, origin, through):
    world = main_world(context)
    metadata = metadata_of(light_row(world, world.backend.current("story-1")))
    assert metadata["origin"] == origin and metadata["appliedBy"] == ME and metadata["appliedThrough"] == through, metadata
    assert metadata["addedBy"] == ME and metadata["sha256"] == hashlib.sha256(world.files["c-1"][0]).hexdigest() and metadata["candidateId"] == world.candidates["c-1"], metadata


@then("the Story is not published")
def not_published(context):
    world = main_world(context)
    assert all(row.get("status") != "published" and not row.get("versionPublishedAt") for row in versions(world)), versions(world)
    assert world.backend.current("story-1")["status"] == "draft"


def comparable(answer):
    """The answer without ids and times: what is left is what the command did."""
    def clean(value):
        if isinstance(value, dict):
            return {key: clean(item) for key, item in value.items() if not re.search(r"(^id$|Id$|At$|^versionNumber$)", key)}
        if isinstance(value, list):
            return [clean(item) for item in value]
        return value
    result = answer.get("result", answer)
    if isinstance(result, dict):   # the guidance tripwire's advice to an agent caller is not what the command did (the hosted caller here is an agent, the CLI a person)
        result = {key: value for key, value in result.items() if key != "guidanceNotRead"}
        if "warnings" in result:
            result["warnings"] = [item for item in result["warnings"] if item not in ("guidance-not-read",) and not (isinstance(item, dict) and item.get("code") == "guidance-not-read")] or None
            if result["warnings"] is None:
                result.pop("warnings")
    return clean(result)


@then("the apply answer equals the hosted answer apart from ids and times")
def equals_hosted(context):
    cli = main_world(context)
    hosted = context.hosted_world
    assert cli.status == 0, (cli.out, cli.err)
    assert hosted.answer["ok"], hosted.answer
    assert comparable(cli.answer) == comparable(hosted.answer), (comparable(cli.answer), comparable(hosted.answer))
    assert comparable(cli.answer)["patch"]["frontMatter"]["image"] == "assets/4f099da1/cover.png"


@then("the new version names c-2's picture and the row records the cover it replaced")
def names_second(context):
    world = main_world(context)
    new = world.backend.current("story-1")
    front = front_matter_of(new)
    assert new["versionNumber"] == 3 and front["image"] == "assets/4f099da1/second.png" and front["imageDark"] == "assets/4f099da1/second.dark.png", front
    replaced = metadata_of(light_row(world, new))["replaced"]
    assert replaced["frontMatter"]["image"] == "assets/4f099da1/cover.png" and replaced["frontMatter"]["imageDark"] == "assets/4f099da1/cover.dark.png", replaced
    assert replaced["bodyLine"].startswith('::image{src="assets/4f099da1/cover.png"') and new["bodyMarkus"].count("::image") == 1, new["bodyMarkus"]


@then("a newer version names the earlier cover again")
def earlier_cover_back(context):
    world = main_world(context)
    newest = world.backend.current("story-1")
    front = front_matter_of(newest)
    assert newest["versionNumber"] == 4 and front["image"] == "assets/4f099da1/cover.png" and front["imageDark"] == "assets/4f099da1/cover.dark.png" and front["imageAlt"] == ALT, front
    assert front["coverImage"]["srcPath"] == "assets/4f099da1/cover.png" and "second" not in newest["bodyMarkus"] and "cover.png" in newest["bodyMarkus"]
    assert sorted(metadata_of(row)["srcPath"] for row in rows_of(world, newest)) == ["assets/4f099da1/cover.dark.png", "assets/4f099da1/cover.png"], rows_of(world, newest)
    assert world.answer["result"]["restored"] == "previous-cover"


@then('the new cover is stored as "{src}" and the file "{key}" still holds the first picture')
def numbered(context, src, key):
    world = main_world(context)
    assert front_matter_of(world.backend.current("story-1"))["image"] == src, front_matter_of(world.backend.current("story-1"))
    objects = world.backend.placer.objects
    assert objects[key][0] == world.files["c-1"][0] and objects["media/" + src][0] == world.files["c-2"][0], sorted(objects)
    assert objects[key][0] != objects["media/" + src][0]


@then('the body has an image line with the credit "{credit}" and the stored path')
def inline_line(context, credit):
    world = main_world(context)
    body = world.backend.current("story-1")["bodyMarkus"]
    assert f'::image{{src="assets/4f099da1/photo.png" alt="A photograph of the vote" credit="{credit}"}}' in body and "image" not in front_matter_of(world.backend.current("story-1")), body


@then('the row records the credit "{credit}" and the source "{source}"')
def row_credit(context, credit, source):
    world = main_world(context)
    metadata = metadata_of(light_row(world, world.backend.current("story-1")))
    assert metadata["credit"] == credit and metadata["sourceUrl"] == source and metadata["licence"] == "CC BY 4.0" and metadata["ours"] is False, metadata


@then("the cover record says the picture is ours and keeps no credit")
def cover_record_ours(context):
    from papyrus_content.story_illustration import cover_is_third_party

    world = main_world(context)
    record = front_matter_of(world.backend.current("story-1"))["coverImage"]
    assert record["ours"] is True and "credit" not in record and cover_is_third_party(record) is False, record


@then("the body has no credit")
def no_credit(context):
    world = main_world(context)
    assert world.answer["ok"] and "credit" not in world.backend.current("story-1")["bodyMarkus"]
    assert "credit" not in front_matter_of(world.backend.current("story-1"))["coverImage"]


@then('the picture\'s review state is "{state}" and the row records the site\'s review setting "{setting}"')
def review_state_and_setting(context, state, setting):
    world = main_world(context)
    metadata = metadata_of(light_row(world, world.backend.current("story-1")))
    assert metadata["reviewStatus"] == state and metadata["imageReview"] == setting and metadata["appliedByKind"] == "agent" and "reviewedBy" not in metadata, metadata
    assert world.answer["result"]["reviewStatus"] == state


@then('the picture\'s review state is "{state}" and the row records who reviewed it')
def review_state_and_who(context, state):
    world = main_world(context)
    assert world.status == 0, (world.out, world.err)
    metadata = metadata_of(light_row(world, world.backend.current("story-1")))
    assert metadata["reviewStatus"] == state and metadata["reviewedBy"] == ME and metadata["reviewedAt"] and metadata["appliedByKind"] == "person", metadata


TOOL_CODE = {"stale_version": "stale_revision", "human_required": "forbidden", "invalid_input": "invalid_argument"}


def refused_with(world, code):
    """The tools say an operation's refusal in their own words: stale_version is stale_revision, human_required is forbidden and invalid_input is invalid_argument."""
    error = world.answer.get("error") or {}
    return not world.answer.get("ok", False) and error.get("code") == TOOL_CODE.get(code, code)


def nothing_changed(world):
    items, media, objects = world.before
    assert len(world.backend.items) == items and len(world.backend.media_assets) == media and dict(world.backend.placer.objects) == objects, world.answer


@then('the answer is "{code}" and nothing is copied')
def answer_and_nothing_copied(context, code):
    world = main_world(context)
    assert refused_with(world, code), world.answer
    nothing_changed(world)


@then('the answer is "{code}" and story-1 has no new version and no new MediaAsset row')
def answer_no_new_version(context, code):
    world = main_world(context)
    assert refused_with(world, code), world.answer
    assert [row["versionNumber"] for row in versions(world)] == [1] and not world.backend.media_assets, versions(world)


@then("nothing is copied")
def nothing_copied(context):
    nothing_changed(main_world(context))


@then("the copied files are still in the site's media and no row points at them")
def copied_stay(context):
    world = main_world(context)
    assert sorted(world.backend.placer.objects) == ["media/assets/4f099da1/cover.dark.png", "media/assets/4f099da1/cover.png"], sorted(world.backend.placer.objects)
    assert not world.backend.media_assets
    world.stored_before_retry = dict(world.backend.placer.objects)
    world.puts_before_retry = len(world.backend.placer.put_calls)


@then("the new version uses the same two stored paths and nothing is stored twice")
def retry_reuses(context):
    world = main_world(context)
    assert sorted(world.backend.placer.objects) == sorted(world.stored_before_retry) and len(world.backend.placer.put_calls) == world.puts_before_retry, world.backend.placer.put_calls
    new = world.backend.current("story-1")
    assert sorted(metadata_of(row)["srcPath"] for row in rows_of(world, new)) == ["assets/4f099da1/cover.dark.png", "assets/4f099da1/cover.png"]


@then("it is refused and nothing is copied")
def refused_nothing_copied(context):
    world = main_world(context)
    assert not world.answer["ok"] and "alt" in json.dumps(world.answer), world.answer
    nothing_changed(world)


@then('the answer is "{code}" saying a credit is needed and nothing is copied')
def credit_needed(context, code):
    world = main_world(context)
    assert refused_with(world, code) and "credit" in json.dumps(world.answer), world.answer
    nothing_changed(world)


@then('the answer is "{code}" saying a dark picture is needed and nothing is copied')
def dark_needed(context, code):
    world = main_world(context)
    assert refused_with(world, code) and "dark picture" in json.dumps(world.answer), world.answer
    nothing_changed(world)


@then("the answer is refused and nothing is copied")
def refused_and_nothing_copied(context):
    world = main_world(context)
    assert not world.answer.get("ok", False), world.answer
    nothing_changed(world)


def grants():
    done = subprocess.run(["npx", "tsx", "scripts/picture-storage-grants.ts"], cwd=ROOT, capture_output=True, text=True, check=True)
    return json.loads(done.stdout.strip().splitlines()[-1])


@then("the hosted tools function's role allows no write to the media bucket")
def tools_no_write(context):
    tools = grants()["tools"]
    actions = [action for statement in tools for action in statement["actions"]]
    assert actions and all(action.startswith("s3:Get") for action in actions), tools
    assert not any("media" in resource for statement in tools for resource in statement["resources"]), tools


@then('"images apply" is in the commands the site\'s hosted tools offer')
def apply_offered(context):
    from papyrus_content.hosted_commands import hosted_commands

    everything_on = {"PAPYRUS_MCP_STORY_PUBLISH_REQUEST_ENABLED": "true", "PAPYRUS_MCP_STORY_DRAFT_ENABLED": "true", "PAPYRUS_MCP_REFERENCE_SINGLE_TENANT": "true"}
    for tenant in (None, "tenant"):
        offered = hosted_commands(everything_on, tenant=tenant, single_publication=True)
        assert "images apply" in offered and "images unapply" in offered, (tenant, sorted(word for word in offered if word.startswith("images")))


@then('the image function\'s role may write only "{media_prefix}", the candidate prefix and "{topics_prefix}" (the topics write door)')
def image_function_scope(context, media_prefix, topics_prefix):
    image = grants()["image"]
    writes = [statement for statement in image if any(action.startswith("s3:Put") for action in statement["actions"])]
    assert len(writes) == 3, image
    assert all(any(prefix in resource for prefix in (media_prefix, "newsroom/payloads/item/", topics_prefix)) for statement in writes for resource in statement["resources"]), writes
    assert not any("Delete" in action for statement in image for action in statement["actions"]), image


@then("the image function's role may list the media bucket, so a key that holds nothing answers \"not found\"")
def image_function_may_list(context):
    image = grants()["image"]
    listing = [statement for statement in image if "s3:ListBucket" in statement["actions"]]
    assert len(listing) == 2, image   # the bucket for a free key, and the bucket limited to topics/ by a prefix condition (the topics write door)
    assert not any("/media/" in resource or "/newsroom/" in resource for statement in listing for resource in statement["resources"]), listing


@then("the image function's role reads every key apply reads")
def image_function_reads_what_apply_reads(context):
    image = [statement for statement in grants()["image"] if "s3:GetObject" in statement["actions"]]
    for prefix in ("/media/assets/*", "/newsroom/payloads/item/*"):
        assert any(prefix in resource for statement in image for resource in statement["resources"]), (prefix, image)


@given('a dedicated site whose records carry the tenant "{tenant}"')
def dedicated_tenant_site(context, tenant):
    context.site_tenant = tenant


@then("the site backend builds the image function with that tenant as PAPYRUS_TENANT_ID")
def image_function_built_with_tenant(context):
    wire = (ROOT / "amplify" / "functions" / "image-service" / "wire.ts").read_text(encoding="utf-8")
    block = wire[wire.index('if (followUps !== undefined && followUps.tenantId !== "")'):]
    block = block[:block.index("\n  }\n")]
    assert 'lambda.addEnvironment("PAPYRUS_TENANT_ID", followUps.tenantId);' in block, block
    backend = (ROOT / "amplify" / "site-backend.ts").read_text(encoding="utf-8")
    assert re.search(r'wireImageService\(backend, tenancyMode !== "shared" \? \{ brandId: [^,]+, tenantId: backendTenantId \}', backend), "the site backend no longer hands the image function its tenant"


@then('the image function\'s own client finds a Story by slug through the tenant\'s slug index for "{tenant}"')
def function_client_reads_tenant_index(context, tenant):
    from papyrus_content.image_service import default_client_factory

    asked: list[tuple[str, dict]] = []

    def answer(query, variables=None, **_):
        field = query.split("{", 1)[1].split("(", 1)[0].strip()
        asked.append((field, variables or {}))
        return {field: {"items": [], "nextToken": None}}

    with patch.dict(os.environ, {"PAPYRUS_TENANT_ID": tenant}):
        client = default_client_factory({"PAPYRUS_GRAPHQL_ENDPOINT": HOSTED_ENVIRONMENT["PAPYRUS_GRAPHQL_ENDPOINT"]})()
    client.graphql = answer
    client.list_by_index("itemBySlug", "story-1")
    assert client.tenant_id == tenant
    assert asked == [("itemByTenantSlug", {"tenantSlug": f"{tenant}#story-1", "limit": 100, "nextToken": None})], asked


# --- where an inline picture goes -----------------------------------------------------------------

ARTICLE = "Opening one.\n\nOpening two.\n\n## What changed\n\nChange one.\n\nChange two.\n\n## Further sources\n\n- A source\n"


@given("the text of story-1 has an opening, a section \"What changed\" and a section \"Further sources\"")
def article_text(context):
    main_world(context).backend.current("story-1")["bodyMarkus"] = ARTICLE


@when('I apply "{alias}" with --use inline and the option {option}')
def apply_inline_placed(context, alias, option):
    world = main_world(context)
    world.before = (len(world.backend.items), len(world.backend.media_assets), dict(world.backend.placer.objects))
    ask(context, world, expand(world, f"images apply {alias} --story story-1 --use inline --version-id V --alt 'A photograph of the vote' {option}"))
    assert world.answer["ok"] or "heading" in str(world.answer), world.answer


def _body(context) -> str:
    return main_world(context).backend.current("story-1")["bodyMarkus"]


@then('the picture\'s line is after the opening and before the heading "{heading}"')
def after_opening(context, heading):
    body = _body(context)
    assert body.index("Opening two.\n\n::image{") + 1 and body.index("::image") < body.index(f"## {heading}") and body.count("::image") == 1, body
    assert body.index("::image") < body.index("## Further sources"), body


@then('the picture\'s line is right below the heading "{heading}"')
def below_heading(context, heading):
    assert f"## {heading}\n\n::image{{" in _body(context), _body(context)


@then("the picture's line is after the third paragraph")
def after_third(context):
    assert "Change one.\n\n::image{" in _body(context), _body(context)


@then('the answer is "{code}" and the headings "{first}" and "{second}" are listed')
def refused_listing_headings(context, code, first, second):
    world = main_world(context)
    error = world.answer["error"]
    assert error["code"] == code and first in error["message"] and second in error["message"], error
    assert (len(world.backend.items), len(world.backend.media_assets), dict(world.backend.placer.objects)) == world.before
