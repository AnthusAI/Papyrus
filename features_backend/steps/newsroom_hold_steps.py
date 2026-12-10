"""Steps for features_backend/platform/newsroom-hold.feature: the real hold code against an in-memory backend that enforces deny statements the way DynamoDB and S3 do."""
from __future__ import annotations

import copy
import fnmatch
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from behave import given, then, when
from botocore.exceptions import ClientError

SRC_ROOT = Path(__file__).resolve().parents[2] / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "procedures" / "newsroom" / "tests"))

import test_monitoring_router as router_tests  # noqa: E402
from papyrus_content import newsroom_hold as hold  # noqa: E402
from papyrus_content import newsroom_hold_aws as hold_aws  # noqa: E402
from papyrus_content.backend_copy import apply_plan, build_plan, FieldSpec, ModelSchema  # noqa: E402
from papyrus_content.backend_copy_commands import describe_source_hold, read_source_hold  # noqa: E402
from papyrus_content.monitoring_cloud import DynamoStore, run_collection  # noqa: E402
from papyrus_content.monitoring_router import RouterStore  # noqa: E402
from papyrus_content.operator_errors import hold_refusal_text  # noqa: E402

ACCOUNT = "ACCOUNT"
REGION = "us-east-1"
ROOT_STACK = "amplify-example-main"
STARTED = datetime(2026, 12, 10, 15, 30, 0, tzinfo=timezone.utc)
LATER = datetime(2026, 12, 11, 9, 0, 0, tzinfo=timezone.utc)
TABLES = ("Item", "PublishedItem", "Reference")
BUCKET = "example-storage"
OWN_TABLE_STATEMENT = {"Sid": "AllowReader", "Effect": "Allow", "Principal": {"AWS": f"arn:aws:iam::{ACCOUNT}:role/reader"}, "Action": "dynamodb:GetItem", "Resource": f"arn:aws:dynamodb:{REGION}:{ACCOUNT}:table/Item"}
OWN_BUCKET_STATEMENT = {"Sid": "DenyInsecureTransport", "Effect": "Deny", "Principal": "*", "Action": "s3:*", "Resource": [f"arn:aws:s3:::{BUCKET}/*"], "Condition": {"Bool": {"aws:SecureTransport": "false"}}}
WRITE_CALLS = {
    "save a version": ("dynamodb:PutItem", "Item"),
    "publish a Story": ("dynamodb:UpdateItem", "PublishedItem"),
    "add a Reference": ("dynamodb:PutItem", "Reference"),
    "upload a picture": ("s3:PutObject", BUCKET),
}


def client_error(code: str, operation: str) -> ClientError:
    return ClientError({"Error": {"Code": code, "Message": code}}, operation)


def table_arn(name: str) -> str:
    return f"arn:aws:dynamodb:{REGION}:{ACCOUNT}:table/{name}"


class FakeDynamo:
    def __init__(self) -> None:
        self.policies: dict[str, dict] = {}
        self.writes: list[str] = []

    def get_resource_policy(self, ResourceArn):
        if ResourceArn not in self.policies:
            raise client_error("PolicyNotFoundException", "GetResourcePolicy")
        return {"Policy": json.dumps(self.policies[ResourceArn]), "RevisionId": "r"}

    def put_resource_policy(self, ResourceArn, Policy, ExpectedRevisionId=None):
        self.writes.append(ResourceArn)
        self.policies[ResourceArn] = json.loads(Policy)

    def delete_resource_policy(self, ResourceArn, ExpectedRevisionId=None):
        self.writes.append(ResourceArn)
        self.policies.pop(ResourceArn, None)


class FakeS3:
    def __init__(self) -> None:
        self.policies: dict[str, dict] = {}
        self.writes: list[str] = []

    def get_bucket_policy(self, Bucket):
        if Bucket not in self.policies:
            raise client_error("NoSuchBucketPolicy", "GetBucketPolicy")
        return {"Policy": json.dumps(self.policies[Bucket])}

    def put_bucket_policy(self, Bucket, Policy):
        self.writes.append(Bucket)
        self.policies[Bucket] = json.loads(Policy)

    def delete_bucket_policy(self, Bucket):
        self.writes.append(Bucket)
        self.policies.pop(Bucket, None)


class FakeCloudFormation:
    def list_stack_resources(self, StackName, NextToken=None):
        summaries = [{"ResourceType": "Custom::AmplifyDynamoDBTable", "LogicalResourceId": f"{name}Table", "PhysicalResourceId": name, "ResourceStatus": "CREATE_COMPLETE"} for name in TABLES]
        summaries.append({"ResourceType": "AWS::S3::Bucket", "LogicalResourceId": "SiteBucket397A1860", "PhysicalResourceId": BUCKET, "ResourceStatus": "CREATE_COMPLETE"})
        return {"StackResourceSummaries": summaries}


class FakeFunctions:
    def __init__(self, backend) -> None:
        self.backend = backend

    def get_function_configuration(self, FunctionName):
        return {"Environment": {"Variables": {"PAPYRUS_SCHEDULE_NAME_PREFIX": "papyrus-pub-example-"}}}


class FakeScheduler:
    def __init__(self, backend) -> None:
        self.backend = backend

    def list_schedules(self, NamePrefix, NextToken=None):
        return {"Schedules": [{"Name": name} for name in self.backend.schedules if name.startswith(NamePrefix)]}


class FakeSession:
    region_name = REGION

    def __init__(self, backend) -> None:
        self.backend = backend

    def client(self, name):
        return {"cloudformation": self.backend.cloudformation, "dynamodb": self.backend.dynamodb, "s3": self.backend.s3, "lambda": self.backend.functions,
                "scheduler": self.backend.scheduler, "sts": self}[name]

    def get_caller_identity(self):
        return {"Account": ACCOUNT}


class FakeBackend:
    """A newsroom backend whose tables and bucket evaluate their policies: a matching Deny refuses a write with the text AWS gives."""

    def __init__(self) -> None:
        self.dynamodb, self.s3, self.cloudformation = FakeDynamo(), FakeS3(), FakeCloudFormation()
        self.functions, self.scheduler = FakeFunctions(self), FakeScheduler(self)
        self.schedules: list[str] = []
        self.rows: dict[str, list[str]] = {name: [] for name in TABLES}
        self.objects: list[str] = []

    def session(self) -> FakeSession:
        return FakeSession(self)

    def policy_for(self, resource: str) -> tuple[dict | None, str]:
        if resource == BUCKET:
            return self.s3.policies.get(BUCKET), f"arn:aws:s3:::{BUCKET}/media/picture.png"
        return self.dynamodb.policies.get(table_arn(resource)), table_arn(resource)

    def refused(self, action: str, resource: str) -> str | None:
        policy, arn = self.policy_for(resource)
        for statement in hold.policy_statements(policy):
            actions = statement["Action"] if isinstance(statement["Action"], list) else [statement["Action"]]
            resources = statement["Resource"] if isinstance(statement["Resource"], list) else [statement["Resource"]]
            if statement["Effect"] == "Deny" and action in actions and any(fnmatch.fnmatch(arn, pattern) for pattern in resources):
                return (f"GraphQL request failed: User: arn:aws:sts::{ACCOUNT}:assumed-role/data-role/session is not authorized to perform: {action} on resource: {arn} "
                        "with an explicit deny in a resource-based policy")
        return None

    def write(self, action: str, resource: str) -> None:
        refusal = self.refused(action, resource)
        if refusal:
            raise RuntimeError(refusal)
        (self.objects if resource == BUCKET else self.rows[resource]).append(action)

    def read(self, action: str, resource: str) -> None:
        if self.refused(action, resource):
            raise RuntimeError("a read was refused")


def hold_session(context):
    return hold_aws.open_hold_session(context.backend.session(), ROOT_STACK, REGION, ACCOUNT)


def put_hold_on(context, moment=STARTED):
    context.hold_report = hold_aws.hold_on(hold_session(context), lambda: moment)


def snapshot_policies(backend: FakeBackend):
    return copy.deepcopy((backend.dynamodb.policies, backend.s3.policies))


@given("a newsroom backend with the Item, PublishedItem and Reference tables and a storage bucket")
def step_backend(context):
    context.backend = FakeBackend()


@given("the backend already carries its own policy statements on a table and on the bucket")
def step_own_statements(context):
    context.backend.dynamodb.policies[table_arn("Item")] = {"Version": "2012-10-17", "Statement": [copy.deepcopy(OWN_TABLE_STATEMENT)]}
    context.backend.s3.policies[BUCKET] = {"Version": "2012-10-17", "Statement": [copy.deepcopy(OWN_BUCKET_STATEMENT)]}
    context.before = snapshot_policies(context.backend)


@given("an operator has put the newsroom on hold")
def step_on_hold(context):
    context.before = snapshot_policies(context.backend)
    put_hold_on(context)


@given("a hold that reached the Item table and the bucket but not the Reference table")
def step_partial_hold(context):
    session = hold_session(context)
    for target in session.targets:
        if target.name == "Reference":
            continue
        state = hold_aws.read_policy(session.clients, target)
        statement = (hold.table_hold_statement if target.kind == "table" else hold.bucket_hold_statement)(hold.hold_statement_id(STARTED), target.arn)
        hold_aws.write_policy(session.clients, state, hold.with_hold_statement(state.policy, statement))
    context.backend.dynamodb.writes.clear()
    context.backend.s3.writes.clear()


@when("an operator puts the newsroom on hold")
def step_put_on_hold(context):
    put_hold_on(context)


@when("an operator puts the newsroom on hold again later")
def step_put_on_hold_again(context):
    context.backend.dynamodb.writes.clear()
    context.backend.s3.writes.clear()
    put_hold_on(context, LATER)


@when("an operator lifts the hold")
def step_lift(context):
    context.hold_report = hold_aws.hold_off(hold_session(context))


@when("an operator asks for the hold status")
def step_status(context):
    context.hold_report = hold_aws.hold_status(hold_session(context))


@when("someone tries to {call}")
def step_write_attempt(context, call):
    action, resource = WRITE_CALLS[call]
    context.attempt_error = None
    try:
        context.backend.write(action, resource)
    except RuntimeError as error:
        context.attempt_error = error


@then("the call is refused with a message saying the newsroom is on hold for a move")
def step_refused_message(context):
    assert context.attempt_error is not None, "the write was accepted"
    context.shown = hold_refusal_text(str(context.attempt_error))
    assert context.shown and context.shown.startswith("This newsroom is on hold for a move"), context.shown


@then("the message says reading works and saving is refused until the hold is lifted")
def step_reading_works_message(context):
    assert context.shown.endswith("Reading works; saving is refused until the hold is lifted."), context.shown


@then("no credential advice is added to the message")
def step_no_advice(context):
    assert "sso login" not in context.shown and "papyrus login" not in context.shown and "credentials" not in context.shown.lower(), context.shown


@then("reading a Story and the public pages are unaffected")
def step_reads_work(context):
    context.backend.read("dynamodb:GetItem", "Item")
    context.backend.read("dynamodb:Query", "PublishedItem")
    context.backend.read("s3:GetObject", BUCKET)


@then("every statement the backend already carried is still there, unchanged")
def step_statements_kept(context):
    after = snapshot_policies(context.backend)
    for resource, policies in zip(("dynamodb", "s3"), after):
        for key, before_policy in context.before[0 if resource == "dynamodb" else 1].items():
            kept = [entry for entry in hold.policy_statements(policies[key]) if not hold.is_hold_statement(entry)]
            assert kept == hold.policy_statements(before_policy), (key, kept)


@then("each table and the bucket gained one hold statement")
def step_one_hold_statement(context):
    for name in TABLES:
        assert sum(hold.is_hold_statement(entry) for entry in hold.policy_statements(context.backend.dynamodb.policies[table_arn(name)])) == 1, name
    assert sum(hold.is_hold_statement(entry) for entry in hold.policy_statements(context.backend.s3.policies[BUCKET])) == 1


@then("no policy was written")
def step_nothing_written(context):
    assert context.backend.dynamodb.writes == [] and context.backend.s3.writes == []


@then("the hold still says it started at the first moment")
def step_first_moment(context):
    assert context.hold_report.state == "held" and context.hold_report.since == STARTED


@then("the status says the hold is partial and names the Reference table")
def step_partial_status(context):
    assert context.hold_report.state == "partial" and context.hold_report.open_names == ["Reference"], context.hold_report.to_dict()


@then("putting the hold on finishes it with the original start time")
def step_finish_partial(context):
    put_hold_on(context, LATER)
    assert context.hold_report.state == "held" and context.hold_report.since == STARTED


@when("an editor opens the console")
def step_open_console(context):
    context.banner = hold_aws.read_hold_answer(table_arn("Item"), context.backend.dynamodb)


@then("the banner answer says the newsroom is held and since when it started")
def step_banner_held(context):
    assert context.banner == {"held": True, "since": STARTED.isoformat()}, context.banner


@then("the banner answer says the newsroom is not held")
def step_banner_open(context):
    assert context.banner == {"held": False, "since": None}, context.banner


@then("saving a version works again")
def step_saving_works(context):
    context.backend.write("dynamodb:PutItem", "Item")
    assert context.backend.rows["Item"] == ["dynamodb:PutItem"]


@then("the policies the backend had before the hold are exactly as they were")
def step_policies_restored(context):
    assert snapshot_policies(context.backend) == context.before


@then("a policy that held nothing else is gone")
def step_empty_policy_gone(context):
    assert table_arn("Reference") not in context.backend.dynamodb.policies and BUCKET not in context.backend.s3.policies


COPY_FIELDS = {"id": FieldSpec("id", "ID", False, False, None), "title": FieldSpec("title", "String", False, False, None)}


class StoryRows:
    """The Item rows of a newsroom as the copy reads and writes them; a write goes through the backend, so a hold on it refuses the write."""

    def __init__(self, rows, backend=None):
        self.rows, self.backend, self.writes = [dict(row) for row in rows], backend, []

    def model_names(self):
        return ["Item"]

    def schema(self, model):
        return ModelSchema(model, ("id",), COPY_FIELDS, COPY_FIELDS)

    def iterate_rows(self, model, field_names):
        for row in self.rows:
            yield {name: row.get(name) for name in field_names}

    def create_row(self, model, row):
        self.writes.append(("create", row["id"]))
        self.rows.append(dict(row))

    def update_row(self, model, row):
        self.writes.append(("update", row["id"]))


class NoObjects:
    objects: dict = {}

    def list_objects(self):
        return []


@given("a source newsroom on hold with two Stories")
def step_source_held(context):
    put_hold_on(context)
    context.source_rows = StoryRows([{"id": "a", "title": "A"}, {"id": "b", "title": "B"}])


@given("an empty target newsroom")
def step_empty_target_newsroom(context):
    context.target_rows = StoryRows([])


@given("a source newsroom that is not on hold")
def step_source_open(context):
    pass


@when("copy-backend runs twice")
def step_copy_twice(context):
    context.runs = []
    for _ in range(2):
        context.target_rows.writes.clear()
        plan = build_plan(context.source_rows, context.target_rows, requested_models=["Item"], source_store=NoObjects(), target_store=NoObjects(), selected_prefixes=[], selected_keys=[])
        apply_plan(plan, context.target_rows, NoObjects(), NoObjects())
        source_hold = read_source_hold(f"stack:{ROOT_STACK}", context.backend.session(), lambda profile: context.backend.session())
        context.runs.append((plan, describe_source_hold(source_hold)))
        context.between_error = None
        try:
            context.backend.write("dynamodb:PutItem", "Item")
        except RuntimeError as error:
            context.between_error = error


@when("copy-backend reports on the source")
def step_copy_reports(context):
    source_hold = read_source_hold(f"stack:{ROOT_STACK}", context.backend.session(), lambda profile: context.backend.session())
    context.header = describe_source_hold(source_hold)


@then("each run says the source newsroom is held since the time the hold started")
def step_headers_held(context):
    for _, header in context.runs:
        assert header.startswith("source newsroom: held since ") and hold.format_since(STARTED) in header, header


@then("the second run plans no create, update or copy")
def step_second_run_plans_nothing(context):
    plan = context.runs[1][0]
    entry = plan.model("Item")
    assert not entry.created and not entry.updated and entry.unchanged == 2, entry.to_dict()
    assert context.target_rows.writes == []


@then("a write attempted between the runs would have been refused")
def step_write_between_refused(context):
    assert context.between_error is not None and hold_refusal_text(str(context.between_error))


@then("the report says the source is not held and writes may land after this copy")
def step_report_open(context):
    assert context.header == "source newsroom: not held: writes may land after this copy", context.header


@given("a monitor with one Story ready to deliver to a newsroom that is on hold")
def step_monitor_ready(context):
    context.table_ = router_tests.collected_table(router_tests.ONE_FEED)
    context.store, context.cyclotron = router_tests.setup_router(context.table_)
    context.delivery = router_tests.HeldDelivery()


@when("the router delivers while the hold is on")
def step_router_held(context):
    import contextlib
    import io

    context.log = io.StringIO()
    with contextlib.redirect_stdout(context.log):
        context.result = router_tests.go(context.table_, context.store, context.cyclotron, deliver=context.delivery)


@then("the delivery is refused and kept for a later run")
def step_delivery_kept(context):
    state = context.table_.items[("MONITOR#hn", "ROUTE#101#000001")]["publications"]["anth-us"]
    assert not state["delivered"] and state["attempts"] == 1 and context.result["counts"]["deliveryFailed"] >= 1
    assert state["lastError"].startswith("This newsroom is on hold for a move")
    assert context.table_.items[("MONITOR#hn", "DISC#101#000001")]["routing"] == "decided"


@then("the router logs it as held, not as an error to fix")
def step_logged_held(context):
    lines = [json.loads(line) for line in context.log.getvalue().splitlines() if line.startswith("{") and '"delivery"' in line]
    assert lines and lines[0]["delivery"] == "held" and "tried again after the hold is lifted" in lines[0]["message"], lines


@when("the hold is lifted and the router runs again")
def step_router_again(context):
    context.delivery.held = False
    route = context.table_.items[("MONITOR#hn", "ROUTE#101#000001")]
    router_tests.go(context.table_, context.store, context.cyclotron, now=int(route["nextAttemptAt"]), deliver=context.delivery)


@then("the held Reference is delivered after the lift")
def step_reference_delivered(context):
    assert context.table_.items[("MONITOR#hn", "ROUTE#101#000001")]["publications"]["anth-us"]["delivered"]


@given("the newsroom has two Stories scheduled to publish")
def step_scheduled(context):
    context.backend.schedules = ["papyrus-pub-example-0123456789abcdef", "papyrus-pub-example-fedcba9876543210"]
    context.backend.cloudformation = type("WithFunction", (), {"list_stack_resources": lambda self, StackName, NextToken=None: {"StackResourceSummaries": [
        *FakeCloudFormation().list_stack_resources(StackName)["StackResourceSummaries"],
        {"ResourceType": "AWS::Lambda::Function", "PhysicalResourceId": "content-actions-example", "ResourceStatus": "CREATE_COMPLETE"}]}})()


@when("an operator tries to put the newsroom on hold")
def step_try_hold(context):
    context.refusal = None
    try:
        put_hold_on(context)
    except hold_aws.HoldError as error:
        context.refusal = str(error)


@then("the hold is refused naming both scheduled publishes")
def step_refused_scheduled(context):
    assert context.refusal and all(name in context.refusal for name in context.backend.schedules), context.refusal


@then("nothing was changed on any table or bucket")
def step_nothing_changed(context):
    assert context.backend.dynamodb.policies == {} and context.backend.s3.policies == {}
    assert context.backend.dynamodb.writes == [] and context.backend.s3.writes == []
