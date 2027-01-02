"""Steps for features_backend/stories/item-create-keeps-language.feature. Everything is in memory: no network, no AWS."""
from __future__ import annotations

import sys
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from papyrus_content.graphql_authoring import PapyrusGraphQLAuthoringClient  # noqa: E402


class RecordingClient(PapyrusGraphQLAuthoringClient):
    """The real client, with the network replaced by a list of the requests it would send."""

    def __init__(self):
        super().__init__("https://example.org/graphql", header_factory=lambda body: {}, tenant_id=None, site_tenant=False)
        self.requests = []

    def graphql(self, query, variables=None):
        self.requests.append(variables)
        return {}


@given("a client with no stored Item")
def step_no_stored_item(context):
    context.item_client = RecordingClient()
    context.item_client.get_record = lambda model, record_id: None
    context.item_client.primary_language = lambda: "en"


@when("a new Item is saved through upsert")
def step_upsert_item(context):
    context.item_client.upsert("Item", {"id": "item-a-v1", "lineageId": "item-a", "versionNumber": 1, "type": "article", "title": "A"})


@then("the create request names the Item's language and language group")
def step_item_language(context):
    sent = context.item_client.requests[-1]["input"]
    assert sent.get("language") == "en" and sent.get("languageGroupId"), sent
