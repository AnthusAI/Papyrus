"""`papyrus stories save-revision-from-files --images` with sign-in only (features_backend/stories/story-version-images.feature), and the tenant site's pictures
(features_backend/tenancy/tenant-story-images.feature).

Every save runs the real command line (``grammar_cli``) as a signed-in editor against the bridge's site (``stories_bridge.SiteOverFake``): the site's data is the in-memory authoring
fake, and beside it are the upload slots, the media bucket (``context.s3_objects``) and the image function behind ``imageWrite``, which runs ``image_service.handle`` over a
DynamoDB transaction that checks the real conditions. The command line holds no AWS credentials: asking for an AWS client fails the scenario. The repair and renditions commands
of the tenant feature still use the person's identity-pool access to the bucket, faked behind ``boto3.client``.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import shlex
import sys
import tempfile
from pathlib import Path
from unittest import mock

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT, REPO_ROOT / "procedures" / "newsroom" / "tests"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from botocore.exceptions import ClientError  # noqa: E402
from PIL import Image  # noqa: E402

from papyrus_content import renditions_commands, story_commands, story_images  # noqa: E402
from papyrus_content.projection import runtime  # noqa: E402
from papyrus_content.renditions import DirectoryRenditionStore, meta_key, settings_from_mapping  # noqa: E402
from procedures.newsroom.tests.renditions_fixtures import LEGACY_IMAGE_SETTINGS, FakeMediaBucket, load_renditions_handler, projector_with_images  # noqa: E402
from papyrus_content.markus_import import media_id_for  # noqa: E402
from papyrus_content.publishing import ItemFields, PublishError, publish_item, save_item  # noqa: E402
from fake_client import FakeAuthoringClient  # noqa: E402
from stories_bridge import SiteOverFake, run_stories, save_revision_from_files  # noqa: E402

LINEAGE = "story-hello"
NOW = "2026-10-05T12:00:00Z"
FRONT = "title: Hello\n"
ME = "Edie Editor"
POOL = "us-east-1:example-identity-pool"
ID_TOKEN = "header.claims.id-token-of-the-signed-in-editor"
ISSUER = "https://cognito-idp.us-east-1.amazonaws.com/us-east-1_example"
TEMP_CREDENTIALS = {"AccessKeyId": "ASIATEMP", "SecretKey": "temp-secret", "SessionToken": "temp-token"}


class FakeS3:
    """The media bucket as the repair and renditions commands reach it with the person's identity-pool access."""

    def __init__(self, credentials: dict | None):
        self.credentials = credentials
        self.puts: list[str] = []
        self.copies: list[tuple[str, str]] = []

    objects: dict = {}
    events: list = []   # the keys the bucket announced (every put and copy), which is what wakes the renditions function

    def head_object(self, Bucket, Key):
        if Key not in self.objects:
            raise ClientError({"Error": {"Code": "404"}}, "HeadObject")
        return {"Metadata": {"sha256": self.objects[Key]["sha256"]}, "ContentType": self.objects[Key]["type"]}

    def put_object(self, Bucket, Key, Body, ContentType, Metadata):
        self.puts.append(Key)
        self.events.append(Key)
        self.objects[Key] = {"bytes": Body.read(), "type": ContentType, "sha256": Metadata["sha256"]}

    def copy_object(self, Bucket, Key, CopySource, MetadataDirective, **fields):
        self.copies.append((CopySource["Key"], Key))
        self.events.append(Key)
        self.objects[Key] = dict(self.objects[CopySource["Key"]])

    def get_paginator(self, name):
        objects = self.objects

        class Paginator:
            def paginate(self, Bucket, Prefix):
                yield {"Contents": [{"Key": key} for key in sorted(objects) if key.startswith(Prefix)]}

        return Paginator()


class FakeIdentity:
    def __init__(self, record: dict):
        self.record = record

    def get_id(self, IdentityPoolId, Logins):
        self.record["get_id"] = {"pool": IdentityPoolId, "logins": Logins}
        return {"IdentityId": "us-east-1:identity"}

    def get_credentials_for_identity(self, IdentityId, Logins):
        self.record["credentials_for"] = {"identity": IdentityId, "logins": Logins}
        return {"Credentials": dict(TEMP_CREDENTIALS)}


def write_png(path: Path, width: int, height: int, colour: tuple = (10, 20, 30)) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (width, height), colour).save(path)


def body_with(directive: str, n: int = 2) -> str:
    return f"Version {n}.\n\n{directive}\n"


@given("I am signed in to the site as an editor, with no AWS credentials")
def step_signed_in(context):
    environment = {key: value for key, value in os.environ.items() if not key.startswith("AWS_")}
    patcher = mock.patch.dict(os.environ, environment, clear=True)
    patcher.start()
    context.add_cleanup(patcher.stop)
    assert not [key for key in os.environ if key.startswith("AWS_")]


@given('a story "{slug}" with a first draft')
def step_story(context, slug):
    context.slug = slug
    context.client = FakeAuthoringClient()
    context.client.endpoint = "https://example.test/graphql"
    context.tmp = tempfile.mkdtemp(prefix="story-images-")
    context.tmp_dirs.append(context.tmp)
    save_item(
        context.client,
        ItemFields(type="article", slug=slug, section="articles", front_matter_yaml=FRONT, body_markus="First.\n",
                   aliases=[], id=f"{LINEAGE}-v1"),
        actor="t", now=NOW,
    )
    context.client.update_record("Item", {"id": f"{LINEAGE}-v1", "lineageId": LINEAGE, "versionNumber": 1, "versionState": "current"})
    context.s3_objects = {}
    context.s3_events = []
    context.s3_clients = []
    context.identity_record = {}
    context.results = []
    context.requires_dark = False
    context.site = SiteOverFake(context.client, actor=ME, bucket=context.s3_objects, bucket_events=context.s3_events)


@given("a folder of pictures")
def step_folder(context):
    context.folder = Path(context.tmp) / "pictures"
    context.folder.mkdir()


@given('the folder holds "{first}" at {w1:d} by {h1:d} pixels and "{second}" at {w2:d} by {h2:d} pixels')
def step_two_pictures(context, first, w1, h1, second, w2, h2):
    write_png(context.folder / first, w1, h1)
    write_png(context.folder / second, w2, h2, (200, 210, 220))


@given('the folder holds "{name}" at {width:d} by {height:d} pixels')
def step_one_picture(context, name, width, height):
    write_png(context.folder / name, width, height)


@given('the folder holds "{name}" larger than 10 MB')
def step_huge(context, name):
    (context.folder / name).write_bytes(b"\0" * (10 * 1024 * 1024 + 1))


@given('the folder holds a file "{name}" with some text')
def step_text_file(context, name):
    (context.folder / name).write_text("not a picture")


@given("the folder holds cover.png, cover.dark.png, chart.png and chart.figure.json")
def step_cover_and_figure(context):
    write_png(context.folder / "cover.png", 800, 450)
    write_png(context.folder / "cover.dark.png", 800, 450, (220, 220, 220))
    write_png(context.folder / "chart.png", 800, 400, (40, 90, 140))
    (context.folder / "chart.figure.json").write_text(json.dumps({"audience": "Readers", "shows": "The budget", "complements": "The text", "embeddedText": False, "textLabels": 0}))


@given('the draft\'s front matter says "image: cover.png" and "imageDark: cover.dark.png" and its body has an image line for "chart.png"')
def step_cover_draft(context):
    context.front_text = "title: Hello\nimage: cover.png\nimageDark: cover.dark.png\n"
    context.body_text = body_with('::image{src="chart.png" alt="A chart"}')


@given("this site requires a dark picture for every figure")
def step_requires_dark(context):
    context.requires_dark = True


@given('"{name}" is larger than the limit')
def step_too_large(context, name):
    (context.folder / name).write_bytes((context.folder / name).read_bytes()[:8] + b"\0" * (10 * 1024 * 1024 + 1))


@given('the new text is an image line for "{name}"')
def step_image_line(context, name):
    context.body_text = body_with(f'::image{{src="{name}" alt="A chart"}}')


@given('the new text is an image line with src "{name}" and srcDark "{dark}"')
def step_image_line_dark(context, name, dark):
    context.body_text = body_with(f'::image{{src="{name}" srcDark="{dark}" alt="A chart"}}')


@given('the new text has a Markdown picture "{first}" and a Markdown picture "{second}"')
def step_markdown(context, first, second):
    context.body_text = body_with(f"![First]({first})\n\n![Second]({second})")


@given('the front matter names the card picture "{image}"')
def step_front_image(context, image):
    context.front_text = f"title: Hello\nimage: {image}\n"


@given('the front matter names the card pair "{image}" and "{dark}"')
def step_front_pair(context, image, dark):
    context.front_text = f"title: Hello\nimage: {image}\nimageDark: {dark}\n"


def fake_boto_client(context):
    def factory(service, **kwargs):
        if service == "cognito-identity":
            return FakeIdentity(context.identity_record)
        assert service == "s3", service
        credentials = kwargs.get("aws_access_key_id")
        client = FakeS3(None if credentials is None else {"key": credentials, "token": kwargs.get("aws_session_token")})
        client.objects = context.s3_objects
        client.events = context.s3_events
        context.s3_clients.append(client)
        return client

    return factory


def no_aws(service, **kwargs):
    raise AssertionError(f"the signed-in command asked for an AWS {service} client")


def run_save(context, *, json_output: bool = True, extra: str = "", version_id: str | None = None) -> None:
    flags = "--json" if json_output else ""
    front_text = getattr(context, "front_text", None)
    if front_text is not None:
        flags += f" --front-matter {shlex.quote(front_text)}"
    site = context.site
    before = {"slots": site.slot_requests, "puts": len(site.puts)}
    patches = [
        mock.patch("boto3.client", no_aws),
        mock.patch("papyrus_content.figures.records.site_requires_dark_figures", lambda client: context.requires_dark),
        mock.patch("papyrus_content.editorial_commands.check_saved_version_best_effort", lambda item_id, execute=None: {"itemId": item_id, "notChecked": "test"}),
    ]
    with contextlib.ExitStack() as stack:
        for patch in patches:
            stack.enter_context(patch)
        ran = save_revision_from_files(site, LINEAGE, context.body_text, "pictures", images=str(context.folder), extra=f"{flags} {extra}".strip(), version_id=version_id)
    answer = None
    if json_output and ran.status == 0:
        answer = json.loads(ran.out)["result"]
    context.results.append({"output": ran.out, "error": None if ran.status == 0 else ran.text, "answer": answer,
                            "slots": site.slot_requests - before["slots"], "puts": len(site.puts) - before["puts"]})
    context.result = context.results[-1]


@when("the story is saved with the folder of pictures")
def step_save(context):
    run_save(context)


@when("the save of the folder of pictures is planned")
@when("I save with --dry-run")
def step_plan(context):
    run_save(context, json_output=False, extra="--dry-run")


@when("the story is saved again with the same text and the same folder")
def step_save_again(context):
    run_save(context)


@when("I save with a version id that is no longer current")
def step_save_stale(context):
    run_save(context, version_id=f"{LINEAGE}-v0")


@when("I run the same command twice")
def step_twice(context):
    run_save(context)
    run_save(context)


@when('I run "papyrus stories save-revision-from-files --help"')
def step_help(context):
    ran = run_stories(context.site, "stories save-revision-from-files --help")
    context.help_text = ran.text


def versions(context):
    return sorted((row for row in context.client.tables["Item"].values() if row.get("lineageId") == LINEAGE), key=lambda row: int(row["versionNumber"]))


def new_version(context):
    return versions(context)[-1]


def media_rows(context, item_id):
    return context.client.list_by_index("mediaAssetsByItemAndSortKey", item_id)


def src_paths(rows):
    return sorted(json.loads(row["metadata"])["srcPath"] for row in rows)


def saved_text(context) -> tuple[str, dict]:
    import yaml

    row = new_version(context)
    return row["bodyMarkus"], yaml.safe_load(json.loads(row["metadata"])["frontMatterYaml"]) or {}


@then("the save succeeds")
def step_succeeds(context):
    assert context.result["error"] is None, context.result["error"]
    assert context.result["answer"]["versionId"] == new_version(context)["id"], context.result["output"]


@then("the second save succeeds")
def step_second_succeeds(context):
    assert len(context.results) == 2
    assert context.results[1]["error"] is None, context.results[1]["error"]


@then('the saved text points at "{src}" with srcDark "{dark}"')
def step_text_dark(context, src, dark):
    text = new_version(context)["bodyMarkus"]
    assert f'src="{src}"' in text and f'srcDark="{dark}"' in text, text


@then('the saved text points at "{src}" with no srcDark')
def step_text_no_dark(context, src):
    text = new_version(context)["bodyMarkus"]
    assert f'src="{src}"' in text and "srcDark" not in text, text


@given("the story's address becomes \"{slug}\"")
@when("the story's address becomes \"{slug}\"")
def step_address(context, slug):
    for row in versions(context):
        context.client.update_record("Item", {"id": row["id"], "slug": slug})


@when('the picture "{name}" is replaced by a different one at {width:d} by {height:d} pixels')
def step_replace_picture(context, name, width, height):
    write_png(context.folder / name, width, height, (90, 60, 30))


@then('the saved text has the Markdown picture "{first}" and the Markdown picture "{second}"')
def step_text_markdown(context, first, second):
    text = new_version(context)["bodyMarkus"]
    assert f"![First]({first})" in text and f"![Second]({second})" in text, text


@then('the saved front matter has the card picture "{image}"')
def step_saved_front_image(context, image):
    assert saved_text(context)[1]["image"] == image, saved_text(context)[1]


@then('the saved front matter has the card pair "{image}" and "{dark}"')
def step_saved_front_pair(context, image, dark):
    saved = saved_text(context)[1]
    assert (saved["image"], saved["imageDark"]) == (image, dark), saved


@then('the new version has media rows for "{first}" and "{second}"')
def step_rows_two(context, first, second):
    assert src_paths(media_rows(context, new_version(context)["id"])) == sorted([first, second])


@then('the new version has media rows for "{first}"')
def step_rows_one(context, first):
    assert src_paths(media_rows(context, new_version(context)["id"])) == [first]


@then('the media row for "{src}" is a body image stored at "{storage}" named "{name}"')
def step_row_fields(context, src, storage, name):
    item_id = new_version(context)["id"]
    row = next(r for r in media_rows(context, item_id) if json.loads(r["metadata"])["srcPath"] == src)
    assert (row["type"], row["role"], row["storagePath"], row["alt"]) == ("image", "body", storage, name), row
    assert row["id"] == media_id_for(item_id, src)
    assert (row["width"], row["height"]) == (800, 400)
    metadata = json.loads(row["metadata"])
    assert metadata["contentType"] == "image/png" and metadata["bytes"] > 0 and len(metadata["sha256"]) == 64
    assert (metadata["origin"], metadata["addedBy"], metadata["through"], metadata["originalFilename"]) == ("upload", ME, "cli", name), metadata


@then('the stored files are "{first}" and "{second}"')
def step_stored_two(context, first, second):
    assert sorted(context.s3_objects) == sorted({first, second})


@then('the stored files are still just "{first}" and "{second}"')
def step_stored_still(context, first, second):
    assert sorted(context.s3_objects) == sorted([first, second])


@then("the new version can be published")
def step_publishable(context):
    assert publish_item(context.client, new_version(context)["id"], actor="t", now=NOW).changed


@then('the plan lists "{name}" with its media id, "{storage}" and its size in bytes')
def step_plan_light(context, name, storage):
    line = next(l for l in context.result["output"].splitlines() if "\timage\tlight\t" in l and f"\t{name}\t" in l)
    size = (context.folder / name).stat().st_size
    assert media_id_for(f"{LINEAGE}-v2", "assets/80a0cdd0/" + name) in line and storage in line and f"{size} bytes" in line, line


@then('the plan lists "{dark}" as the dark version of "{light}"')
def step_plan_dark(context, dark, light):
    line = next(l for l in context.result["output"].splitlines() if "\timage\tdark\t" in l and f"\t{dark}\t" in l)
    assert f"dark of {light}" in line, line


@then("nothing was written to the backend or to storage")
def step_nothing(context):
    assert [row["versionNumber"] for row in versions(context)] == [1], "a version was saved"
    assert not context.client.tables.get("MediaAsset"), "media rows were written"
    assert context.s3_objects == {}, "files were stored"
    assert context.result["slots"] == 0 and context.result["puts"] == 0, context.result


@then('the save is rejected naming "{first}" and "{second}"')
def step_rejected(context, first, second):
    error = context.result["error"]
    assert error is not None, "the save should have been rejected"
    assert first in error and second in error, error


@then("the second save found the stored files already in place")
def step_second_unchanged(context):
    second = context.results[1]
    assert second["puts"] == 0 and second["slots"] == 0, second
    assert second["answer"]["images"] and all(line.startswith("kept: ") for line in second["answer"]["images"]), second["answer"]["images"]


@then('each version has exactly one media row for each of "{first}" and "{second}"')
def step_one_row_each(context, first, second):
    rows = context.client.tables["MediaAsset"].values()
    for item in versions(context)[1:]:
        assert src_paths([r for r in rows if r["itemId"] == item["id"]]) == sorted([first, second])
    assert len({r["id"] for r in rows}) == len(list(rows))


@then("the media ids are the same ones the editor and the Markus import derive from the version and the stored path")
def step_ids(context):
    for item in versions(context)[1:]:
        for row in (r for r in context.client.tables["MediaAsset"].values() if r["itemId"] == item["id"]):
            src = json.loads(row["metadata"])["srcPath"]
            digest = hashlib.sha256(src.encode()).hexdigest()[:10]
            assert row["id"] == f"media-{item['id']}-{digest}"


# -- the signed-in scenarios of PPY-beea64 -------------------------------------------------------------------------------------------------------------

@then("the command is not refused as an operator command")
def step_not_operator(context):
    assert context.result["error"] is None, context.result["error"]
    assert "operator command" not in context.result["output"]


@then("one new version exists whose text names the stored paths")
def step_one_new_version(context):
    assert [row["versionNumber"] for row in versions(context)] == [1, 2]
    body, front = saved_text(context)
    assert 'src="assets/80a0cdd0/chart.png"' in body and "picture-upload-" not in body, body
    assert (front["image"], front["imageDark"]) == ("assets/80a0cdd0/cover.png", "assets/80a0cdd0/cover.dark.png"), front
    assert sorted(context.s3_objects) == ["media/assets/80a0cdd0/chart.png", "media/assets/80a0cdd0/cover.dark.png", "media/assets/80a0cdd0/cover.png"]


@then('it has a MediaAsset row for "{first}", "{second}" and "{third}"')
def step_three_rows(context, first, second, third):
    rows = media_rows(context, new_version(context)["id"])
    assert sorted(row["alt"] for row in rows) == sorted([first, second, third]), rows
    roles = {row["alt"]: json.loads(row["metadata"])["pictureRole"] for row in rows}
    assert roles == {first: "light", second: "dark", third: "light"}, roles
    figure = next(json.loads(row["metadata"]) for row in rows if row["alt"] == third)
    assert figure["figure"] == {"embeddedText": False, "textLabels": 0} and "credit" not in figure, figure


@then("the version's actor is me, via cli")
def step_actor(context):
    assert new_version(context)["versionCreatedBy"] == f"{ME} via cli", new_version(context)["versionCreatedBy"]


@then('the save is refused naming "{name}" and nothing was uploaded or saved')
@then('the save is refused naming "{name}" and no version exists')
def step_refused_naming(context, name):
    assert context.result["error"] is not None and name in context.result["error"], context.result
    assert "Nothing was uploaded or saved" in context.result["error"], context.result["error"]
    assert [row["versionNumber"] for row in versions(context)] == [1]
    assert context.result["slots"] == 0 and context.result["puts"] == 0 and context.s3_objects == {}, context.result


@then("it is refused as stale and no version or MediaAsset row exists")
def step_refused_stale(context):
    assert context.result["error"] is not None and "changed" in context.result["error"].lower(), context.result
    assert [row["versionNumber"] for row in versions(context)] == [1]
    assert not context.client.tables.get("MediaAsset") and context.result["slots"] == 0 and context.s3_objects == {}


@then("the second version names the same stored paths and no file was uploaded again")
def step_same_paths(context):
    first, second = (row["bodyMarkus"] for row in versions(context)[1:])
    assert first == second and 'src="assets/80a0cdd0/chart.png"' in second, (first, second)
    assert context.results[1]["slots"] == 0 and context.results[1]["puts"] == 0, context.results[1]
    assert sorted(context.s3_objects) == ["media/assets/80a0cdd0/chart.png"]


@then("one line per picture is printed and no slot was asked for")
def step_dry_run(context):
    lines = [line for line in context.result["output"].splitlines() if "\tsave-version\timage\t" in line]
    assert [line.split("\t")[4] for line in lines] == ["chart.png"], context.result["output"]
    assert context.result["slots"] == 0 and context.result["puts"] == 0 and [row["versionNumber"] for row in versions(context)] == [1]


@then('the text does not contain "AWS" or "--auth iam"')
def step_help_text(context):
    assert "save-revision-from-files" in context.help_text and "images candidates create" in context.help_text, context.help_text
    assert "AWS" not in context.help_text and "--auth iam" not in context.help_text, context.help_text


# -- tenant sites (features_backend/tenancy/tenant-story-images.feature) ---------------------------------------------------

TENANT_KEY = "media/machines-on-machines/assets/80a0cdd0/chart.png"
ONE_KEY = "media/assets/80a0cdd0/chart.png"
SOURCE = "assets/80a0cdd0/chart.png"
PROJECTION = {"PAPYRUS_PUBLICATION_KIND": "s3-projection"}


@given('the story belongs to the tenant "{tenant}"')
def step_tenant(context, tenant):
    context.tenant = tenant
    context.client.tenant_id = tenant
    for row in context.client.tables["Item"].values():   # the Story's rows are the tenant's, as the real client stamps them
        row["tenantId"] = tenant
    stamp_like_the_graphql_client(context.client, tenant)


def stamp_like_the_graphql_client(client, tenant):
    """The real client runs every write through tenant_stamped_payload; the fake does the same for media rows, so a rewritten key shows up here."""
    from papyrus_content.tenancy import tenant_stamped_payload

    for method in ("upsert", "create_record", "update_record"):
        original = getattr(client, method)

        def stamped(model_name, payload, _original=original):
            if model_name in ("MediaAsset", "PublishedMediaAsset") and "storagePath" in payload:
                payload = {**payload, "storagePath": tenant_stamped_payload(model_name, tenant, payload)["storagePath"]}
            return _original(model_name, payload)

        setattr(client, method, stamped)


@given("an identity pool is configured")
def step_pool(context):
    context.no_pool = False


def site_directory(context) -> Path:
    if not hasattr(context, "site_root"):
        context.site_root = Path(tempfile.mkdtemp(prefix="tenant-site-"))
        context.tmp_dirs.append(str(context.site_root))
        (context.site_root / "static").mkdir()
        (context.site_root / "store").mkdir()
    return context.site_root


@given("the story's picture was saved under the old tenant key")
def step_old_key(context):
    run_save(context)
    objects = context.s3_objects
    objects[TENANT_KEY] = objects.pop(ONE_KEY)
    context.s3_events.clear()
    for row in media_rows(context, new_version(context)["id"]):
        context.client.update_record("MediaAsset", {"id": row["id"], "storagePath": TENANT_KEY})


@given("the story's picture was saved at the one key but its media rows name the old tenant key")
def step_rows_wrong(context):
    run_save(context)
    context.s3_events.clear()
    for row in media_rows(context, new_version(context)["id"]):
        context.client.tables["MediaAsset"][row["id"]]["storagePath"] = TENANT_KEY


@then('the plan copies nothing and re-points the rows to "{new}"')
def step_plan_repoint(context, new):
    out = context.command_output
    assert "\tobject-already-there\t" in out and "\tobject\t" not in out and f"\t{TENANT_KEY}\t->\t{new}" in out, out
    assert "0 object(s) to copy" in out, out


@then("only the rows' storage paths were written")
def step_only_paths(context):
    writes = [(m, set(p)) for m, p in context.client.updates if m in ("MediaAsset", "PublishedMediaAsset")][-len(context.client.tables["MediaAsset"]):]
    assert writes and all(fields == {"id", "storagePath"} for _m, fields in writes), writes
    assert all(key.startswith("media/assets/") for key in context.s3_objects), sorted(context.s3_objects)


@given("the old file is gone from the bucket")
def step_old_gone(context):
    context.s3_objects.pop(TENANT_KEY)


@then('the only stored file is "{key}"')
def step_only_file(context, key):
    assert sorted(context.s3_objects) == [key], sorted(context.s3_objects)


@then('the published media row for "{src}" is stored at "{key}" where the file exists')
def step_published_row_key(context, src, key):
    rows = [r for r in context.client.list_records("PublishedMediaAsset") if json.loads(r["metadata"])["srcPath"] == src]
    assert [r["storagePath"] for r in rows] == [key], rows
    assert key in context.s3_objects, sorted(context.s3_objects)


@then('the media row for "{src}" is stored at "{key}" where the file exists')
def step_row_key_exists(context, src, key):
    step_row_key(context, src, key)
    assert key in context.s3_objects, sorted(context.s3_objects)


@then('the media row for "{src}" is stored at "{key}"')
def step_row_key(context, src, key):
    rows = [r for r in media_rows(context, new_version(context)["id"]) if json.loads(r["metadata"])["srcPath"] == src]
    assert [r["storagePath"] for r in rows] == [key], rows


@when("the bucket announces the stored pictures to the site's image function")
def step_announce(context):
    root = site_directory(context)
    handler = load_renditions_handler()
    settings = settings_from_mapping(LEGACY_IMAGE_SETTINGS)
    handler._loaded["settings"] = settings
    handler._loaded["store"] = DirectoryRenditionStore(root / "store")
    handler._loaded["prefixed"] = handler._loaded["store"]
    bucket = FakeMediaBucket({key: obj["bytes"] for key, obj in context.s3_objects.items()})
    handler._loaded["s3"] = bucket
    context.rendition_results = [
        handler.render_media_object(settings, "media-bucket", key) for key in sorted(set(context.s3_events))
    ]
    context.s3_events.clear()


@then('the renditions exist for "{source}"')
def step_renditions_exist(context, source):
    store = DirectoryRenditionStore(site_directory(context) / "store")
    assert store.get(meta_key(settings_from_mapping(LEGACY_IMAGE_SETTINGS).pipeline, source)) is not None, context.rendition_results


def preflight(context):
    root = site_directory(context)
    projector = projector_with_images(root / "static", LEGACY_IMAGE_SETTINGS, DirectoryRenditionStore(root / "store"))
    row = new_version(context)
    with mock.patch.object(runtime, "load_projector", lambda environ=None, **kw: projector):
        runtime.render_preflight(context.client, row["id"], PROJECTION)


@then("the publish check of the new version passes")
def step_preflight_passes(context):
    preflight(context)


@then("the publish check of the new version is refused before anything is written")
def step_preflight_refused(context):
    context.refusal = None
    try:
        preflight(context)
    except PublishError as error:
        context.refusal = error
    assert context.refusal is not None and context.refusal.code == "page-not-renderable"


@then('the refusal names "{source}", "{key}" and "{command}"')
def step_refusal_names(context, source, key, command):
    message = context.refusal.message
    assert source in message and key in message and command in message, message


def run_command(context, command, flags, extra_environment=None):
    environment = {
        "PAPYRUS_GRAPHQL_AUTH": "user",
        "PAPYRUS_MEDIA_BUCKET": "media-bucket",
        "PAPYRUS_IDENTITY_POOL_ID": POOL,
        "PAPYRUS_TENANT_ID": context.tenant,
    }
    environment.update(extra_environment or {})
    output = io.StringIO()
    context.exit_code = 0
    context.puts_before = put_count(context)
    with contextlib.ExitStack() as stack:
        stack.enter_context(mock.patch.dict(os.environ, environment))
        stack.enter_context(mock.patch.object(story_commands, "create_authoring_client", lambda: (context.client, {})))
        stack.enter_context(mock.patch("boto3.client", fake_boto_client(context)))
        stack.enter_context(mock.patch.object(story_images, "user_identity", lambda: (ID_TOKEN, ISSUER)))
        stack.enter_context(mock.patch("papyrus_content.env.amplify_outputs_path", lambda: Path(context.tmp) / "none.json"))
        stack.enter_context(contextlib.redirect_stdout(output))
        try:
            command(flags)
        except SystemExit as exit_request:
            context.exit_code = exit_request.code
    context.command_output = output.getvalue()


def put_count(context):
    return sum(len(client.puts) for client in context.s3_clients)


@when("the repair is planned")
def step_repair_plan(context):
    context.before = (dict(context.s3_objects), json.dumps(context.client.tables["MediaAsset"], sort_keys=True))
    run_command(context, story_commands.stories_repair_image_paths, ["--story", "story-hello"])


@when("the repair is written")
def step_repair_write(context):
    run_command(context, story_commands.stories_repair_image_paths, ["--story", "story-hello", "--write"])


@then('the plan copies "{old}" to "{new}"')
def step_plan_copies(context, old, new):
    assert f"\tobject\t{old}\t->\t{new}" in context.command_output, context.command_output


@then("nothing was changed by the repair")
def step_nothing_changed(context):
    objects, rows = context.before
    assert objects == context.s3_objects and rows == json.dumps(context.client.tables["MediaAsset"], sort_keys=True)
    assert "dry run" in context.command_output


@then('the story\'s media rows point at "{key}"')
@then('the story\'s media rows still point at "{key}"')
def step_rows_point(context, key):
    rows = context.client.tables["MediaAsset"].values()
    assert rows and {row["storagePath"] for row in rows} == {key}, [row["storagePath"] for row in rows]


@then("both the old and the new file are stored")
def step_both(context):
    assert {TENANT_KEY, ONE_KEY} <= set(context.s3_objects)


@then("no file was uploaded again")
def step_no_upload(context):
    assert put_count(context) == context.puts_before, context.command_output


@then('the repair fails naming "{key}"')
def step_repair_fails(context, key):
    assert context.exit_code == 1 and key in context.command_output, (context.exit_code, context.command_output)


@then("the repair says there is nothing to repair")
def step_nothing_to_repair(context):
    assert "nothing to repair" in context.command_output, context.command_output


@when('renditions are requested for "{source}" by the signed-in editor')
def step_request(context, source):
    context.s3_events.clear()
    run_command(context, renditions_commands.content_renditions, ["--source", source], {"PAPYRUS_MEDIA_BUCKET": "media-bucket"})


@then("the request succeeds and the file was announced again")
def step_request_ok(context):
    assert context.exit_code == 0, context.command_output
    assert context.s3_events == [ONE_KEY], context.s3_events


@then('the request fails naming "{key}" and "{command}"')
def step_request_fails(context, key, command):
    assert context.exit_code == 1 and key in context.command_output and command in context.command_output, context.command_output
