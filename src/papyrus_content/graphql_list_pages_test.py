"""A whole-table list whose page is too large for the data store's time limit reads the same place again in smaller pages (``list_records``)."""

from __future__ import annotations

import pytest

from papyrus_content import graphql_authoring
from papyrus_content.operator_errors import GraphQLRequestError

TIMEOUT = "GraphQL request failed: Client execution did not complete before the specified timeout configuration: 10000 millis"


def client_answering(answer):
    client = graphql_authoring.PapyrusGraphQLAuthoringClient.__new__(graphql_authoring.PapyrusGraphQLAuthoringClient)
    client.tenant_id = None
    client.graphql = answer
    client._rows_with_bare_ids = lambda model, rows: rows
    return client


def test_a_page_that_times_out_is_read_again_from_the_same_token_in_halves():
    asked = []

    def answer(query, variables):
        asked.append((variables["limit"], variables["nextToken"]))
        if variables["limit"] > 250:
            raise GraphQLRequestError(TIMEOUT)
        if variables["nextToken"] is None:
            return {"listPublishedItemSummaries": {"items": [{"id": "a"}], "nextToken": "t1"}}
        return {"listPublishedItemSummaries": {"items": [{"id": "b"}], "nextToken": None}}

    field = graphql_authoring.LIST_DEFINITIONS["PublishedItemSummary"]["field"]
    rows = client_answering(lambda q, v: {field: next(iter(answer(q, v).values()))}).list_records("PublishedItemSummary", page_size=1000)
    assert [row["id"] for row in rows] == ["a", "b"]
    assert asked == [(1000, None), (500, None), (250, None), (250, "t1")]


def test_any_other_refusal_is_raised_at_once():
    def answer(query, variables):
        raise GraphQLRequestError("GraphQL request failed: Not Authorized")

    with pytest.raises(GraphQLRequestError, match="Not Authorized"):
        client_answering(answer).list_records("PublishedItemSummary", page_size=1000)


def test_the_smallest_page_still_timing_out_is_raised():
    def answer(query, variables):
        raise GraphQLRequestError(TIMEOUT)

    with pytest.raises(GraphQLRequestError, match="did not complete"):
        client_answering(answer).list_records("PublishedItemSummary", page_size=100)
