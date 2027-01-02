"""The tenantId backfill's whole-table read survives a store timeout on a page (features_backend/tenancy/backfill-store-timeout.feature)."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest import mock

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content import graphql_authoring  # noqa: E402
from papyrus_content.graphql_authoring import PapyrusGraphQLAuthoringClient  # noqa: E402
from papyrus_content.operator_errors import GraphQLRequestError  # noqa: E402

TIMEOUT = {"path": ["listReferences"], "data": None, "errorType": "DynamoDB:ApiCallTimeoutException",
           "message": "Client execution did not complete before the specified timeout configuration: 10000 millis"}


class TimingOutTable:
    """The store behind a connection: a paged list whose pages time out as the scenario says, answered as AppSync does (a 200 with an error). Every
    row it serves is kept, so a skipped or repeated row shows."""

    def __init__(self, rows: int, *, fail_first_try_of_page: int | None = None, limit_above: int | None = None, always: bool = False):
        self.rows, self.fail_first_try_of_page, self.limit_above, self.always = rows, fail_first_try_of_page, limit_above, always
        self.served: list[int] = []
        self.requests = 0
        self.failed_once = False
        self.variables: dict = {}

    def request(self, method, path, body=None, headers=None):
        self.requests += 1
        self.variables = json.loads(body)["variables"]

    def close(self):
        pass

    def getresponse(self):
        start, limit = int(self.variables.get("nextToken") or 0), self.variables["limit"]
        first_try = self.fail_first_try_of_page is not None and start == self.fail_first_try_of_page and not self.failed_once
        if self.always or first_try or (self.limit_above is not None and limit > self.limit_above):
            self.failed_once = True
            answer = {"data": {"listReferences": None}, "errors": [TIMEOUT]}
        else:
            end = min(start + limit, self.rows)
            self.served.extend(range(start, end))
            answer = {"data": {"listReferences": {"items": [{"id": f"r{index}", "tenantId": None} for index in range(start, end)],
                                                  "nextToken": str(end) if end < self.rows else None}}}
        return mock.Mock(status=200, reason="OK", read=lambda: json.dumps(answer).encode("utf-8"))


def reader(context) -> PapyrusGraphQLAuthoringClient:
    client = PapyrusGraphQLAuthoringClient(endpoint="https://example.test/graphql", header_factory=lambda payload: {}, tenant_id=None,
                                           site_tenant=False)
    client._connection = context.table_api
    client._pause_before_retry = lambda attempt: None
    return client


@given("a table of {rows:d} rows read {page:d} at a time whose page from row 2 times out once")
def second_page_times_out(context, rows, page):
    context.table_api, context.page_size = TimingOutTable(rows, fail_first_try_of_page=2), page


@given("a table of {rows:d} rows read {page:d} at a time whose pages of more than {limit:d} rows always time out")
def large_pages_time_out(context, rows, page, limit):
    context.table_api, context.page_size = TimingOutTable(rows, limit_above=limit), page


@given("a table of {rows:d} rows whose every page always times out")
def every_page_times_out(context, rows):
    context.table_api, context.page_size = TimingOutTable(rows, always=True), 1000


@when("the backfill reads every row of the table")
def read_every_row(context):
    context.result, context.error = None, None
    with mock.patch.object(graphql_authoring, "MIN_OWNER_PAGE_SIZE", 2):
        try:
            context.result = reader(context).list_row_owners("Reference", page_size=context.page_size)
        except GraphQLRequestError as error:
            context.error = error


@then("all {rows:d} rows were read exactly once")
def all_rows_once(context, rows):
    assert context.error is None, context.error
    assert [row["id"] for row in context.result] == [f"r{index}" for index in range(rows)], context.result
    assert context.table_api.served == list(range(rows))


@then("the read failed with the store timeout and returned no partial list")
def read_failed(context):
    assert context.result is None and context.error is not None and "Client execution did not complete" in str(context.error)


def client_with(bodies):
    client = reader(mock.Mock(table_api=None))
    client._connection = Canned(bodies)
    return client


class Canned:
    """Answers each request with the next canned body; counts the requests."""

    def __init__(self, bodies):
        self.bodies, self.requests = list(bodies), 0

    def request(self, *args, **kwargs):
        self.requests += 1

    def getresponse(self):
        body = json.dumps(self.bodies.pop(0))
        return mock.Mock(status=200, reason="OK", read=lambda: body.encode("utf-8"))

    def close(self):
        pass


TIMEOUT_ANSWER = {"data": {"listReferences": None}, "errors": [TIMEOUT]}
ROWS_ANSWER = {"data": {"listReferences": {"items": [{"id": "r0"}], "nextToken": None}}}


@when("the client is sent a read answered with the store timeout once and then with rows")
def read_after_timeout(context):
    context.client = client_with([TIMEOUT_ANSWER, ROWS_ANSWER])
    context.read_result = context.client.graphql("query List { listReferences { items { id } } }")


@then("the client returned the rows after one repeat")
def rows_after_repeat(context):
    assert context.read_result["listReferences"]["items"] == [{"id": "r0"}]
    assert context.client._connection.requests == 2


@when("the client is sent a write answered with the store timeout")
def write_after_timeout(context):
    context.write_client = client_with([TIMEOUT_ANSWER, ROWS_ANSWER])
    try:
        context.write_client.graphql("mutation Update { updateReference(input: {id: \"r0\"}) { id } }")
    except GraphQLRequestError:
        pass


@then("the client sent the write once")
def write_sent_once(context):
    assert context.write_client._connection.requests == 1
