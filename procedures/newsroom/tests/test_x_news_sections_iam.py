"""The router's ``x-news-sections`` task (PPY-298fbe) holds every AppSync field it asks for, on every publication's API.

IAM on the data API is per operation (``types/Query/fields/...``), and an index query is named by its index (``listNewsroomSectionsByEnabledStatusAndSortOrder``),
not by its model, so a grant of ``listNewsroomSections`` or ``listReferences`` does not cover it. The first run on Machines on Machines failed with 401 for that
reason. This test runs the task against a recording client, so the list of fields comes from the code, and fails when RouterRole's policies in the template do not
grant one of them on any of the eight publication APIs.
"""
from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from field_recorder import FieldRecorder  # noqa: E402
from test_reference_medium_iam import PUBLICATION_APIS, Loader, TEMPLATE, grants  # noqa: E402
from papyrus_content.announcements.x_news_sections import run_x_news_sections  # noqa: E402

import yaml  # noqa: E402

CONFIG = {"sourceType": "x-news", "binding": {"endpoint": "https://abc.appsync-api.us-east-1.amazonaws.com/graphql", "tenantId": "tenant-a", "corpusId": "corpus-a"}}
EVENT = {"task": "x-news-sections", "monitorId": "news-a", "sectionIds": None, "countDays": 30, "observedAt": datetime(2026, 12, 15, tzinfo=timezone.utc).isoformat()}


class Backend:
    """Index partitions of a site with one enabled Section that has one core concept."""

    def list_by_index(self, index_name, key_value, **options):
        if index_name == "newsroomSectionsByEnabledStatus":
            return [{"id": "s1", "enabled": True, "shortTitle": "Models", "sortOrder": 1, "coreConcepts": '[{"conceptLineageId": "c1"}]'}] if key_value == "enabled" else []
        if index_name == "semanticNodesByLineage":
            return [{"id": "n1", "lineageId": "c1", "versionState": "current", "versionNumber": 1, "displayName": "Language model", "aliases": ["LLM"]}]
        return [{"id": "r1"}]   # referencesByTopicScopeAndTopicDate


def fields_the_task_asks_for() -> set[str]:
    recorder = FieldRecorder(Backend())
    run_x_news_sections(EVENT, CONFIG, lambda endpoint, tenant: recorder)
    return {field for _, field in recorder.fields}


@pytest.fixture(scope="module")
def router_grants():
    resources = yaml.load(TEMPLATE.read_text(), Loader=Loader)["Resources"]
    return grants(resources, "RouterRole")


def test_the_recording_sees_the_three_index_reads_the_task_makes():
    assert fields_the_task_asks_for() == {"listNewsroomSectionsByEnabledStatusAndSortOrder", "listReferencesByTopicScopeAndTopicDate", "listSemanticNodesByLineageAndVersion"}


@pytest.mark.parametrize("api", PUBLICATION_APIS)
def test_the_router_holds_every_field_the_x_news_sections_task_asks_for_on_every_publication(router_grants, api):
    held = router_grants.get(api, set()) | router_grants.get("*", set())
    missing = fields_the_task_asks_for() - held
    assert not missing, f"RouterRole has no grant for {sorted(missing)} on {api}; add it to a RouterRole policy in infra/monitoring/papyrus-monitoring.yaml"
