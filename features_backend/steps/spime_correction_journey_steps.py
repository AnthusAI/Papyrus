"""Exercise real publish, private snapshot capture, keyed history reads, site projection and suppression in one local flow."""
from contextlib import ExitStack
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import boto3
from behave import given, then, when
from features_backend.fixtures.spime_page import opened_history
from papyrus_content.spime_query import _JsonDeserializer
from moto import mock_aws
from boto3.dynamodb.types import TypeSerializer

from features_backend.fixtures.tool_session import AGENT
from papyrus_content.page_refresh.service import RefreshService
from papyrus_content.projection.engine import ProjectionContext
from papyrus_content.projection.source import PublishedContentSource
from papyrus_content.projection.standard.projector import StandardMarkusProjector
from papyrus_content.projection.writers import LocalDirectoryWriter
from papyrus_content.publishing import ItemFields, save_item
from papyrus_content.story_operations import Services
from papyrus_content.story_operations_test import Site
from papyrus_content.story_reporting import save_story_version
from papyrus_content.tenancy import TENANCY_MODE_ENVIRONMENT_VARIABLE
from procedures.newsroom.tests.standard_frontend_content_support import DirectorySite, settings
from procedures.newsroom.tests.test_page_refresh import FakeCloudFront


def identity(app):
    return {"issuer": "https://town.test", "sub": "staff-account", "claims": {"sub": "staff-account", "aud": app, "cognito:groups": ["editor"]}}


def action(state, field, arguments, app):
    result = state.handler.handler({"fieldName": field, "arguments": {"input": arguments}, "identity": identity(app)})
    assert result.get("ok"), result
    return result


@given("a budget article whose sixth published version came from its twelfth private draft before rollout")
def budget_story(context):
    stack = ExitStack()
    context.add_cleanup(stack.close)
    stack.enter_context(mock_aws())
    env = {TENANCY_MODE_ENVIRONMENT_VARIABLE: "dedicated", "PAPYRUS_TENANT_ID": "", "AWS_DEFAULT_REGION": "us-east-1",
           "PAPYRUS_STORY_ACTIVITY_TABLE": "History", "PAPYRUS_PUBLISHED_ITEM_TABLE": "Published", "PAPYRUS_MEDIA_BUCKET_NAME": "newsroom-media",
           "PAPYRUS_USER_POOL_ISSUER": "https://town.test", "CURATION_WEB_CLIENT_ID": "web", "CURATION_CLI_CLIENT_ID": "cli", "CURATION_MCP_CLIENT_ID": "mcp"}
    stack.enter_context(patch.dict("os.environ", env))
    db = boto3.client("dynamodb")
    for name, keys in [("History", ("storyKey", "eventKey")), ("Published", ("id",))]:
        db.create_table(TableName=name, KeySchema=[{"AttributeName": k, "KeyType": "RANGE" if i else "HASH"} for i, k in enumerate(keys)],
                        AttributeDefinitions=[{"AttributeName": k, "AttributeType": "S"} for k in keys], BillingMode="PAY_PER_REQUEST")
    boto3.client("s3").create_bucket(Bucket="newsroom-media")

    class Newsroom(Site):
        def get_record(self, model, key):
            if model != "PublishedItem":
                return super().get_record(model, key)
            image = db.get_item(TableName="Published", Key={"id": {"S": key}}, ConsistentRead=True).get("Item")
            return {k: _JsonDeserializer().deserialize(v) for k, v in image.items()} if image else None

        def upsert(self, model, row):
            if model != "PublishedItem":
                return super().upsert(model, row)
            # The pre-rollout AppSync mutation and the later native transaction share this table.
            db.put_item(TableName="Published", Item={k: TypeSerializer().serialize(v) for k, v in row.items() if v is not None})

        def list_published_item_summaries(self):
            published = self.get_record("PublishedItem", "published-budget")
            return [published] if published else []

    client = Newsroom()
    handler_file = Path(__file__).resolve().parents[2] / "amplify/functions/content-actions/handler.py"
    spec = spec_from_file_location("budget_editor", handler_file)
    handler = module_from_spec(spec)
    spec.loader.exec_module(handler)
    hooks = 'def page_body(page):\n    if page.kind == "item":\n        return page.fragment + page.story_spime(mode="detailed")\n'
    site = DirectorySite(settings(hooks="hooks.py"), [], {"hooks.py": hooks})
    stack.callback(site.cleanup)
    projector = StandardMarkusProjector.from_static_directory(site.static, environ=site.environ)
    def projection(_):
        return ProjectionContext(source=PublishedContentSource(client), projector=projector, writer=LocalDirectoryWriter(site.out))

    refresh = RefreshService(distribution_id="town-edge", context=lambda: projection(client), cloudfront=FakeCloudFront(), emit_metric=False)
    services = Services(dynamodb=db, activity_table="History", suppression_refresh=lambda lineage: refresh.rerender("story", lineage=lineage, confirm=True),
                        invalidation_complete=lambda _distribution, _request: True)
    stack.enter_context(patch.object(handler, "authoring_client", return_value=client))
    stack.enter_context(patch.object(handler, "projection_context", side_effect=projection))
    stack.enter_context(patch.object(handler, "projection_configured", return_value=True))
    stack.enter_context(patch.object(handler, "story_command_services", return_value=services))
    state = context.budget_journey = SimpleNamespace(handler=handler, client=client, site=site, refresh=refresh)
    front = "title: Town budget\n"
    version = save_item(client, ItemFields("article", "town-budget", "posts", front, "Private outline.", [], id="budget"), actor="Reporter")
    for number in range(2, 13):
        body = "The council approved **$1.5 million**." if number == 12 else f"Budget working text {number}."
        version = save_story_version(client, "budget", front_matter_yaml=front, body_markus=body, actor="Desk", change_reason="Editing")
        if number % 2 == 0:
            with patch("papyrus_content.publishing.utc_now_iso", return_value=f"2025-12-{number:02}T12:00:00Z"):
                baseline = action(state, "publishItem", {"id": version["id"]}, "web")
    assert baseline["projected"] and baseline["versionNumber"] == 6 and version["versionNumber"] == 12, baseline
    state.page_key, = [key for key in baseline["itemPaths"] if key.endswith(".html")]
    assert "$1.5 million" in site.text(state.page_key)
    client.create_record("EditorialCheckSettings", {"id": "settings", "spimesRolloutAt": "2026-01-01T00:00:00Z"})
    state.draft = save_story_version(client, "budget", front_matter_yaml=front, body_markus="The council approved **$150,000**.", actor="Desk",
                                     change_reason="Private editorial note")


@when("an authenticated interactive agent publishes the correction with the council minutes, once an editor approves it")
def publish_budget(context):
    state = context.budget_journey
    correction = {"id": state.draft["id"], "publicCorrection": "We corrected the appropriation.",
                  "publicEvidenceUrl": "https://town.example/minutes", "publicEvidenceLabel": "Council minutes", "provenance": AGENT}
    # The story is live, so the agent's correction first waits for a person (publish_gate.py); an editor approves it, and the agent publishes it.
    held = state.handler.handler({"fieldName": "publishItem", "arguments": {"input": correction}, "identity": identity("mcp")})
    assert held["ok"] is False and held["errors"][0]["code"] == "approval-required", held
    from papyrus_content.review_requests import answer_review
    answer_review(state.client, held["details"]["reviewRequestId"], decision="approve", by="staff-account", roles=["editor"])
    result = action(state, "publishItem", correction, "mcp")
    assert result["projected"] and state.page_key in result["itemPaths"], result
    state.anchor = "spime-" + result["publicEventId"]


@then("the reader page compares the two amounts and identifies the version, agent and public source")
def corrected_page(context):
    state = context.budget_journey
    page = opened_history(state.site.text(state.page_key), state.site.text)
    detail, = page.xpath('//*[@id=$id]', id=state.anchor)
    state.correction_date, = detail.xpath(".//time/@datetime")
    assert detail.xpath('.//strong[text()="$1.5 million"]') and detail.xpath('.//strong[text()="$150,000"]')
    assert detail.xpath('.//a[@href="https://town.example/minutes" and text()="Council minutes"]')
    assert not page.xpath('//a[@href=$anchor]', anchor="#" + state.anchor), page.text_content()
    for label in ("Before · Version 6", "After · Version 7", "Fixture client", "Fixture model", "Model version unavailable", "We corrected the appropriation."):
        assert label in detail.text_content(), (label, detail.text_content())
    assert all(text not in detail.text_content() for text in ("Version 12", "Version 13", "working text", "Private outline"))
    assert "staff-account" not in page.text_content() and "Private editorial note" not in page.text_content()


@when("an authenticated editor suppresses the old material for that correction")
def suppress_old_budget(context):
    state = context.budget_journey
    result = action(state, "storyCommand", {"operation": "suppress_history", "arguments": {"lineageId": "budget", "correctionId": state.anchor.removeprefix("spime-")}}, "web")
    assert result["suppressionRecorded"] and result["edgeStatus"] == "completed", result


@then("the regenerated page retains the dated correction and omits the withdrawn amount")
def read_after_suppression(context):
    state = context.budget_journey
    page = opened_history(state.site.text(state.page_key), state.site.text)
    detail, = page.xpath('//*[@id=$id]', id=state.anchor)
    assert not page.xpath('//a[@href=$anchor]', anchor="#" + state.anchor), page.text_content()
    assert detail.xpath(".//time/@datetime") == [state.correction_date]
    assert all(text in detail.text_content() for text in ("Correction", "Version 6", "Historical material withheld.")), detail.text_content()
    assert "Version 12" not in detail.text_content() and "Version 13" not in detail.text_content()
    invalidations = [path for call in state.refresh.cloudfront.calls for path in call["InvalidationBatch"]["Paths"]["Items"]]
    assert "/" + state.page_key in invalidations and all("*" not in path for path in invalidations), invalidations
    assert "$150,000" in page.text_content(), page.text_content()
    for file in state.site.out.rglob("*"):
        if file.suffix in (".html", ".md", ".json"):
            assert b"$1.5 million" not in file.read_bytes(), file
