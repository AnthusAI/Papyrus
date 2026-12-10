"""The newsroom write hold: policy merging, putting the hold on and lifting it, partial-hold status, the scheduled-publish refusal and the plain refusal message."""
from __future__ import annotations

import io
import json
from datetime import datetime, timezone
from typing import Any

import botocore.session
import pytest
from botocore.stub import Stubber

from . import newsroom_hold as hold
from . import newsroom_hold_aws as aws
from .newsroom_hold_commands import command
from .operator_errors import OperatorError, hold_refusal_text, report_failure_and_exit_code

STARTED = datetime(2026, 12, 10, 15, 30, 0, tzinfo=timezone.utc)
EARLIER = datetime(2026, 12, 9, 8, 0, 0, tzinfo=timezone.utc)
TABLE = aws.HoldTarget("table", "Item-example", "arn:aws:dynamodb:us-east-1:ACCOUNT:table/Item-example")
OTHER_TABLE = aws.HoldTarget("table", "Reference-example", "arn:aws:dynamodb:us-east-1:ACCOUNT:table/Reference-example")
BUCKET = aws.HoldTarget("bucket", "example-storage", "arn:aws:s3:::example-storage")
TLS_ONLY = {"Sid": "DenyInsecureTransport", "Effect": "Deny", "Principal": "*", "Action": "s3:*", "Resource": ["arn:aws:s3:::example-storage/*"],
            "Condition": {"Bool": {"aws:SecureTransport": "false"}}}
TABLE_READER = {"Sid": "AllowReader", "Effect": "Allow", "Principal": {"AWS": "arn:aws:iam::ACCOUNT:role/reader"}, "Action": "dynamodb:GetItem", "Resource": TABLE.arn}


def policy(*statements: dict[str, Any]) -> dict[str, Any]:
    return {"Version": "2012-10-17", "Statement": list(statements)}


def client(service: str) -> Any:
    return botocore.session.get_session().create_client(service, region_name="us-east-1", aws_access_key_id="test", aws_secret_access_key="test")


class StubbedSession:
    region_name = "us-east-1"

    def __init__(self) -> None:
        self.clients = {name: client(name) for name in ("cloudformation", "dynamodb", "s3", "lambda", "scheduler", "sts")}
        self.stubbers = {name: Stubber(entry) for name, entry in self.clients.items()}
        for stubber in self.stubbers.values():
            stubber.activate()

    def client(self, name: str) -> Any:
        return self.clients[name]

    def finish(self) -> None:
        for stubber in self.stubbers.values():
            stubber.assert_no_pending_responses()


def hold_session(session: StubbedSession, targets: list[aws.HoldTarget], resources: list[dict[str, Any]] | None = None) -> aws.HoldSession:
    return aws.HoldSession(aws.HoldClients(session), "amplify-example-main", "us-east-1", "ACCOUNT", resources or [], targets)


def expect_read(session: StubbedSession, target: aws.HoldTarget, document: dict[str, Any] | None, revision: str = "r1") -> None:
    if target.kind == "table":
        stubber = session.stubbers["dynamodb"]
        if document is None:
            stubber.add_client_error("get_resource_policy", "PolicyNotFoundException", expected_params={"ResourceArn": target.arn})
        else:
            stubber.add_response("get_resource_policy", {"Policy": json.dumps(document), "RevisionId": revision}, {"ResourceArn": target.arn})
    else:
        stubber = session.stubbers["s3"]
        if document is None:
            stubber.add_client_error("get_bucket_policy", "NoSuchBucketPolicy", expected_params={"Bucket": target.name})
        else:
            stubber.add_response("get_bucket_policy", {"Policy": json.dumps(document)}, {"Bucket": target.name})


def expect_put(session: StubbedSession, target: aws.HoldTarget, document: dict[str, Any], revision: str) -> None:
    if target.kind == "table":
        session.stubbers["dynamodb"].add_response("put_resource_policy", {"RevisionId": "next"},
                                                  {"ResourceArn": target.arn, "Policy": json.dumps(document), "ExpectedRevisionId": revision})
    else:
        session.stubbers["s3"].add_response("put_bucket_policy", {}, {"Bucket": target.name, "Policy": json.dumps(document)})


def held_policy(*others: dict[str, Any], target: aws.HoldTarget, moment: datetime = STARTED) -> dict[str, Any]:
    maker = hold.table_hold_statement if target.kind == "table" else hold.bucket_hold_statement
    return policy(*others, maker(hold.hold_statement_id(moment), target.arn))


def test_the_hold_statement_names_the_moment_the_hold_started():
    assert hold.hold_statement_id(STARTED) == "PapyrusNewsroomHold20261210T153000Z"
    assert hold.hold_since_from_statement_id("PapyrusNewsroomHold20261210T153000Z") == STARTED
    assert hold.hold_since_from_statement_id("SomethingElse") is None


def test_the_table_hold_denies_every_write_and_the_bucket_hold_denies_object_writes_only():
    table = hold.table_hold_statement("PapyrusNewsroomHoldX", TABLE.arn)
    assert table["Effect"] == "Deny" and table["Principal"] == "*" and table["Resource"] == TABLE.arn
    assert set(table["Action"]) == {"dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:DeleteItem", "dynamodb:BatchWriteItem",
                                    "dynamodb:PartiQLInsert", "dynamodb:PartiQLUpdate", "dynamodb:PartiQLDelete"}
    bucket = hold.bucket_hold_statement("PapyrusNewsroomHoldX", BUCKET.arn)
    assert bucket["Resource"] == "arn:aws:s3:::example-storage/*"
    assert set(bucket["Action"]) == {"s3:PutObject", "s3:DeleteObject", "s3:DeleteObjectVersion", "s3:PutObjectTagging"}


def test_adding_the_hold_keeps_every_existing_statement_unchanged():
    existing = policy(TLS_ONLY, TABLE_READER)
    merged = hold.with_hold_statement(existing, hold.table_hold_statement("PapyrusNewsroomHold20261210T153000Z", TABLE.arn))
    assert merged["Statement"][:2] == [TLS_ONLY, TABLE_READER] and len(merged["Statement"]) == 3
    assert existing == policy(TLS_ONLY, TABLE_READER)


def test_adding_the_hold_to_a_held_policy_changes_nothing_and_keeps_the_first_moment():
    already = held_policy(TLS_ONLY, target=BUCKET, moment=EARLIER)
    again = hold.with_hold_statement(already, hold.bucket_hold_statement(hold.hold_statement_id(STARTED), BUCKET.arn))
    assert again == already and hold.hold_since(again) == EARLIER


def test_lifting_removes_only_the_hold_statements_and_an_empty_policy_becomes_none():
    assert hold.without_hold_statements(held_policy(TLS_ONLY, target=BUCKET)) == policy(TLS_ONLY)
    assert hold.without_hold_statements(held_policy(target=TABLE)) is None
    assert hold.without_hold_statements(None) is None


def test_on_puts_the_hold_into_every_target_and_keeps_what_was_there():
    session = StubbedSession()
    targets = [TABLE, OTHER_TABLE, BUCKET]
    for target, document in ((TABLE, policy(TABLE_READER)), (OTHER_TABLE, None), (BUCKET, policy(TLS_ONLY))):
        expect_read(session, target, document)
    expect_put(session, TABLE, held_policy(TABLE_READER, target=TABLE), "r1")
    expect_put(session, OTHER_TABLE, held_policy(target=OTHER_TABLE), "NO_POLICY")
    expect_put(session, BUCKET, held_policy(TLS_ONLY, target=BUCKET), "r1")
    for target, document in ((TABLE, held_policy(TABLE_READER, target=TABLE)), (OTHER_TABLE, held_policy(target=OTHER_TABLE)), (BUCKET, held_policy(TLS_ONLY, target=BUCKET))):
        expect_read(session, target, document)
    report = aws.hold_on(hold_session(session, targets), lambda: STARTED)
    session.finish()
    assert report.state == "held" and report.since == STARTED


def test_on_again_while_held_writes_nothing_and_keeps_the_original_since():
    session = StubbedSession()
    for target in (TABLE, BUCKET):
        expect_read(session, target, held_policy(target=target, moment=EARLIER))
        expect_read(session, target, held_policy(target=target, moment=EARLIER))
    report = aws.hold_on(hold_session(session, [TABLE, BUCKET]), lambda: STARTED)
    session.finish()
    assert report.state == "held" and report.since == EARLIER


def test_on_finishes_a_partial_hold_with_the_original_since():
    session = StubbedSession()
    expect_read(session, TABLE, held_policy(target=TABLE, moment=EARLIER))
    expect_read(session, BUCKET, policy(TLS_ONLY))
    expect_put(session, BUCKET, held_policy(TLS_ONLY, target=BUCKET, moment=EARLIER), "r1")
    expect_read(session, TABLE, held_policy(target=TABLE, moment=EARLIER))
    expect_read(session, BUCKET, held_policy(TLS_ONLY, target=BUCKET, moment=EARLIER))
    report = aws.hold_on(hold_session(session, [TABLE, BUCKET]), lambda: STARTED)
    session.finish()
    assert report.state == "held" and report.since == EARLIER


def test_off_removes_only_the_hold_and_deletes_a_policy_that_is_left_empty():
    session = StubbedSession()
    expect_read(session, TABLE, held_policy(target=TABLE))
    expect_read(session, BUCKET, held_policy(TLS_ONLY, target=BUCKET))
    session.stubbers["dynamodb"].add_response("delete_resource_policy", {}, {"ResourceArn": TABLE.arn, "ExpectedRevisionId": "r1"})
    expect_put(session, BUCKET, policy(TLS_ONLY), "r1")
    expect_read(session, TABLE, None)
    expect_read(session, BUCKET, policy(TLS_ONLY))
    report = aws.hold_off(hold_session(session, [TABLE, BUCKET]))
    session.finish()
    assert report.state == "open"


def test_off_deletes_a_bucket_policy_that_is_left_empty():
    session = StubbedSession()
    expect_read(session, BUCKET, held_policy(target=BUCKET))
    session.stubbers["s3"].add_response("delete_bucket_policy", {}, {"Bucket": BUCKET.name})
    expect_read(session, BUCKET, None)
    assert aws.hold_off(hold_session(session, [BUCKET])).state == "open"
    session.finish()


def test_off_on_a_newsroom_that_is_not_held_changes_nothing():
    session = StubbedSession()
    expect_read(session, TABLE, policy(TABLE_READER))
    expect_read(session, TABLE, policy(TABLE_READER))
    assert aws.hold_off(hold_session(session, [TABLE])).state == "open"
    session.finish()


def test_status_reports_a_partial_hold_with_the_targets_that_differ():
    session = StubbedSession()
    expect_read(session, TABLE, held_policy(target=TABLE))
    expect_read(session, OTHER_TABLE, None)
    expect_read(session, BUCKET, held_policy(target=BUCKET))
    report = aws.hold_status(hold_session(session, [TABLE, OTHER_TABLE, BUCKET]))
    session.finish()
    assert report.state == "partial" and report.open_names == ["Reference-example"] and report.held_names == ["Item-example", "example-storage"]
    from .newsroom_hold_commands import describe
    assert any("Reference-example" in line for line in describe(report)) and "hold on" in describe(report)[-1]


def test_on_is_refused_naming_every_scheduled_publish_and_changes_nothing():
    session = StubbedSession()
    resources = [{"ResourceType": "AWS::Lambda::Function", "PhysicalResourceId": "content-actions-example"}]
    session.stubbers["lambda"].add_response("get_function_configuration", {"Environment": {"Variables": {"PAPYRUS_SCHEDULE_NAME_PREFIX": "papyrus-pub-example-"}}},
                                            {"FunctionName": "content-actions-example"})
    session.stubbers["scheduler"].add_response("list_schedules", {"Schedules": [{"Name": "papyrus-pub-example-0123456789abcdef"}, {"Name": "papyrus-pub-example-fedcba9876543210"}]},
                                               {"NamePrefix": "papyrus-pub-example-"})
    with pytest.raises(aws.HoldError) as refused:
        aws.hold_on(hold_session(session, [TABLE, BUCKET], resources), lambda: STARTED)
    session.finish()
    assert "papyrus-pub-example-0123456789abcdef" in str(refused.value) and "papyrus-pub-example-fedcba9876543210" in str(refused.value)
    assert "Nothing was changed" in str(refused.value)


def test_on_goes_ahead_when_the_release_has_no_scheduled_publishing_function():
    session = StubbedSession()
    resources = [{"ResourceType": "AWS::Lambda::Function", "PhysicalResourceId": "other-function"}]
    session.stubbers["lambda"].add_response("get_function_configuration", {"Environment": {"Variables": {"OTHER": "1"}}}, {"FunctionName": "other-function"})
    expect_read(session, BUCKET, None)
    expect_put(session, BUCKET, held_policy(target=BUCKET), "unused")
    expect_read(session, BUCKET, held_policy(target=BUCKET))
    assert aws.hold_on(hold_session(session, [BUCKET], resources), lambda: STARTED).state == "held"
    session.finish()


def test_the_targets_are_found_in_the_stack_and_every_stack_nested_in_it():
    session = StubbedSession()
    stamp = datetime(2026, 12, 1, tzinfo=timezone.utc)

    def summary(kind: str, physical: str) -> dict[str, Any]:
        return {"LogicalResourceId": physical, "PhysicalResourceId": physical, "ResourceType": kind, "LastUpdatedTimestamp": stamp, "ResourceStatus": "CREATE_COMPLETE"}

    cloudformation = session.stubbers["cloudformation"]
    cloudformation.add_response("list_stack_resources", {"StackResourceSummaries": [summary("AWS::CloudFormation::Stack", "nested-data"), {**summary("AWS::S3::Bucket", "example-storage"), "LogicalResourceId": "SiteBucket397A1860"}]},
                                {"StackName": "amplify-example-main"})
    cloudformation.add_response("list_stack_resources", {"StackResourceSummaries": [summary("Custom::AmplifyDynamoDBTable", "Item-example"), {**summary("Custom::AmplifyDynamoDBTable", "Gone-example"), "ResourceStatus": "DELETE_COMPLETE"}],
                                                         "NextToken": "more"}, {"StackName": "nested-data"})
    cloudformation.add_response("list_stack_resources", {"StackResourceSummaries": [summary("Custom::AmplifyDynamoDBTable", "Reference-example"), summary("AWS::IAM::Role", "role")]},
                                {"StackName": "nested-data", "NextToken": "more"})
    opened = aws.open_hold_session(session, "amplify-example-main", "us-east-1", "ACCOUNT")
    session.finish()
    assert [(target.kind, target.name) for target in opened.targets] == [("bucket", "example-storage"), ("table", "Item-example"), ("table", "Reference-example")]
    assert opened.targets[1].arn == TABLE.arn


def test_a_stack_with_no_table_and_no_bucket_is_refused():
    with pytest.raises(aws.HoldError):
        aws.discover_targets([{"ResourceType": "AWS::IAM::Role", "PhysicalResourceId": "role"}], "us-east-1", "ACCOUNT")


def test_the_outputs_must_name_a_stack():
    with pytest.raises(aws.HoldError):
        aws.stack_name_from_spec("amplify_outputs.json")


def test_the_command_stops_before_any_read_when_the_account_is_not_the_expected_one():
    session = StubbedSession()
    session.stubbers["sts"].add_response("get_caller_identity", {"Account": "OTHERACCOUNT", "UserId": "x", "Arn": "arn:aws:iam::OTHERACCOUNT:user/x"})
    with pytest.raises(OperatorError, match="not the expected ACCOUNT"):
        command(["status", "--outputs", "stack:amplify-example-main", "--expect-account", "ACCOUNT"], out=io.StringIO(), session_factory=lambda profile, region: session)
    session.finish()


def test_the_command_prints_the_state_as_json():
    session = StubbedSession()
    session.stubbers["sts"].add_response("get_caller_identity", {"Account": "ACCOUNT", "UserId": "x", "Arn": "arn:aws:iam::ACCOUNT:user/x"})
    stamp = datetime(2026, 12, 1, tzinfo=timezone.utc)
    session.stubbers["cloudformation"].add_response("list_stack_resources", {"StackResourceSummaries": [
        {"LogicalResourceId": "t", "PhysicalResourceId": "Item-example", "ResourceType": "Custom::AmplifyDynamoDBTable", "LastUpdatedTimestamp": stamp, "ResourceStatus": "CREATE_COMPLETE"}]},
        {"StackName": "amplify-example-main"})
    expect_read(session, TABLE, held_policy(target=TABLE))
    out = io.StringIO()
    code = command(["status", "--outputs", "stack:amplify-example-main", "--json"], out=out, session_factory=lambda profile, region: session)
    session.finish()
    printed = json.loads(out.getvalue())
    assert code == 0 and printed["state"] == "held" and printed["since"].startswith("2026-12-10T15:30:00")


REFUSALS = [
    "User: arn:aws:sts::ACCOUNT:assumed-role/data-role/session is not authorized to perform: dynamodb:UpdateItem on resource: arn:aws:dynamodb:us-east-1:ACCOUNT:table/Item-example with an explicit deny in a resource-based policy",
    "An error occurred (AccessDenied) when calling the PutObject operation: User: arn:aws:iam::ACCOUNT:user/x is not authorized to perform: s3:PutObject on resource: \"arn:aws:s3:::example-storage/a\" with an explicit deny in a resource-based policy",
]


@pytest.mark.parametrize("text", REFUSALS)
def test_a_write_refused_by_the_hold_is_recognized(text):
    assert hold.is_hold_refusal(text)
    assert hold_refusal_text(f"GraphQL request failed: {text}").startswith("This newsroom is on hold for a move")


@pytest.mark.parametrize("text", [
    "User: arn:aws:iam::ACCOUNT:user/x is not authorized to perform: dynamodb:PutItem on resource: t because no identity-based policy allows the action",
    "explicit deny in a service control policy",
    "User: x is not authorized to perform: ses:SendEmail with an explicit deny in a resource-based policy",
])
def test_other_refusals_are_not_taken_for_the_hold(text):
    assert not hold.is_hold_refusal(text) and hold_refusal_text(text) is None


def test_the_message_says_since_when_in_the_operators_local_time_and_reading_still_works():
    message = hold.hold_message(STARTED)
    assert message.startswith("This newsroom is on hold for a move since 2026-12-1") and message.endswith("Reading works; saving is refused until the hold is lifted.")
    assert hold.hold_message() == "This newsroom is on hold for a move. Reading works; saving is refused until the hold is lifted."


def test_a_refused_write_is_reported_with_the_plain_message_and_no_credential_advice(capsys):
    code = report_failure_and_exit_code(RuntimeError(REFUSALS[0]))
    printed = capsys.readouterr().err
    assert code == 2 and printed.strip().startswith("This newsroom is on hold for a move") and "sso login" not in printed and "Traceback" not in printed


def test_a_graphql_error_naming_the_hold_raises_the_plain_message_without_credential_advice(monkeypatch):
    from . import graphql_http
    from .operator_errors import GraphQLRequestError

    class Refused:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self):
            return json.dumps({"data": None, "errors": [{"message": REFUSALS[0]}]}).encode()

    monkeypatch.setattr(graphql_http, "graphql_endpoint", lambda: "https://example.appsync-api.us-east-1.amazonaws.com/graphql")
    monkeypatch.setattr(graphql_http, "graphql_request_headers", lambda **kwargs: {})
    monkeypatch.setattr(graphql_http, "load_dotenv", lambda: None)
    monkeypatch.setattr(graphql_http.urllib.request, "urlopen", lambda *args, **kwargs: Refused())
    with pytest.raises(GraphQLRequestError) as refused:
        graphql_http.execute_graphql("mutation { x }")
    assert str(refused.value).startswith("This newsroom is on hold for a move") and "sso login" not in str(refused.value)


def test_the_banner_answer_says_held_and_since_from_the_item_tables_policy():
    session = StubbedSession()
    expect_read(session, TABLE, held_policy(TABLE_READER, target=TABLE, moment=EARLIER))
    answer = aws.read_hold_answer(TABLE.arn, session.client("dynamodb"))
    session.finish()
    assert answer == {"held": True, "since": EARLIER.isoformat()}


def test_the_banner_answer_says_not_held_for_a_table_without_a_hold_or_without_a_policy():
    session = StubbedSession()
    expect_read(session, TABLE, policy(TABLE_READER))
    expect_read(session, TABLE, None)
    assert aws.read_hold_answer(TABLE.arn, session.client("dynamodb")) == {"held": False, "since": None}
    assert aws.read_hold_answer(TABLE.arn, session.client("dynamodb")) == {"held": False, "since": None}
    session.finish()


def test_the_banner_answer_needs_the_item_table_to_be_named():
    with pytest.raises(ValueError, match="PAPYRUS_ITEM_TABLE_ARN"):
        aws.read_hold_answer("")


def test_a_refusal_already_turned_into_the_message_is_still_recognized_with_its_time():
    message = hold.hold_message(STARTED)
    assert hold.is_hold_refusal(message) and hold_refusal_text(f"GraphQL request failed: {message}") == message


def resource(kind: str, logical: str, physical: str) -> dict[str, Any]:
    return {"ResourceType": kind, "LogicalResourceId": logical, "PhysicalResourceId": physical}


def test_only_the_newsroom_content_is_selected_from_a_deployed_backends_resources():
    models = [resource("Custom::AmplifyDynamoDBTable", f"Model{number}Table", f"Model{number}-apiid-NONE") for number in range(51)]
    resources = [
        *models,
        resource("AWS::DynamoDB::Table", "Transactions098C5767", "cli-transactions-table"),
        resource("AWS::DynamoDB::Table", "PublicFormsLimits9FE0C14C", "public-forms-limits-table"),
        resource("AWS::DynamoDB::Table", "StoryActivity1A2B3C4D", "story-activity-table"),
        resource("AWS::DynamoDB::Table", "ReferenceWordTable5E6F7A8B", "reference-word-table"),
        resource("AWS::DynamoDB::Table", "SomeModel0123ABCD", "Extra-apiid-NONE"),
        resource("AWS::S3::Bucket", "SiteBucket397A1860", "site-bucket"),
        resource("AWS::S3::Bucket", "papyrusMediaBucket0DAB24F8", "media-bucket"),
        resource("AWS::S3::Bucket", "PapyrusCmsApiAmplifyCodegenAssetsAmplifyCodegenAssetsBucket77EB96CE", "codegen-bucket"),
        resource("AWS::S3::Bucket", "modelIntrospectionSchemaBucketF566B665", "introspection-bucket"),
    ]
    selected = aws.discover_targets(resources, "us-east-1", "ACCOUNT")
    names = {target.name for target in selected}
    expected = {f"Model{number}-apiid-NONE" for number in range(51)} | {"story-activity-table", "reference-word-table", "Extra-apiid-NONE", "site-bucket", "media-bucket"}
    assert names == expected
    assert sum(target.kind == "table" for target in selected) == 54 and sum(target.kind == "bucket" for target in selected) == 2
    assert not names & {"cli-transactions-table", "public-forms-limits-table", "codegen-bucket", "introspection-bucket"}


def test_the_construct_ids_the_hold_selects_by_are_the_ones_the_typescript_defines():
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    activity = (root / "amplify/data/story-activity.ts").read_text(encoding="utf-8")
    word_index = (root / "amplify/functions/reference-word-index/wire.ts").read_text(encoding="utf-8")
    site_bucket = (root / "amplify/publication/s3-projection.ts").read_text(encoding="utf-8")
    storage = (root / "amplify/storage/resource.ts").read_text(encoding="utf-8")
    assert 'new Table(scope, "StoryActivity"' in activity and "StoryActivity" in aws.PAPYRUS_CONTENT_TABLE_CONSTRUCT_IDS
    assert 'new dynamodb.Table(tableStack, "ReferenceWordTable"' in word_index and "ReferenceWordTable" in aws.PAPYRUS_CONTENT_TABLE_CONSTRUCT_IDS
    assert 'new s3.Bucket(scope, "SiteBucket"' in site_bucket and "SiteBucket" in aws.NEWSROOM_BUCKET_CONSTRUCT_IDS
    assert 'name: "papyrusMedia"' in storage and "papyrusMediaBucket" in aws.NEWSROOM_BUCKET_CONSTRUCT_IDS
