"""The real LinkedIn handler, started and run against AWS stand-ins that refuse everything the function's role is not granted.

The grants are listed in ``amplify/plugins/notifications/linkedin-function-grants.json``; the synth test (``scripts/test-notifications-plugin.ts``) checks the synthesized role grants exactly these."""

from __future__ import annotations

import json
from pathlib import Path

import boto3
import pytest
from botocore.awsrequest import AWSResponse

from papyrus_content.notifications import handler as notifications_handler
from papyrus_content.notifications import runtime as runtime_module

from .linkedin_runtime_test import prepare, submit, build
from .runtime_test import receive, aws  # noqa: F401  (aws is a fixture)

GRANTS = json.loads((Path(__file__).parents[3] / "amplify/plugins/notifications/linkedin-function-grants.json").read_text())
SITE_PARAMETER_PREFIX = "/papyrus/alpha/"
TABLES_BY_NAME_IN_THIS_TEST = {"notifications-table": "notifications-alpha", "connection-table": "x-connection"}


def parameter_is_granted(name: str, writing: bool) -> bool:
    relative = name.removeprefix(SITE_PARAMETER_PREFIX)
    if not writing and relative in GRANTS["parametersRead"]:
        return True
    return any(relative.startswith(prefix) for prefix in GRANTS["parametersReadAndWritePrefixes"])


def refusal_unless_granted(model, params, **_ignored):
    service, operation = model.service_model.service_name, model.name
    refused = False
    if service == "ssm" and operation in ("GetParameter", "PutParameter"):
        refused = not parameter_is_granted(params["body"] and json.loads(params["body"])["Name"], operation == "PutParameter")
    if service == "dynamodb":
        table = json.loads(params["body"]).get("TableName")
        refused = table is not None and table not in {TABLES_BY_NAME_IN_THIS_TEST[name] for name in GRANTS["tablesNamed"]}
    if not refused:
        return None
    response = AWSResponse("https://aws.test", 400, {"x-amzn-ErrorType": "AccessDeniedException"}, None)
    return response, {"Error": {"Code": "AccessDeniedException", "Message": "not granted to this function's role"}, "ResponseMetadata": {"HTTPStatusCode": 400}}


@pytest.fixture
def role_of_the_linkedin_function(monkeypatch: pytest.MonkeyPatch):
    def install() -> None:
        boto3.setup_default_session()
        boto3.DEFAULT_SESSION.events.register("before-call", refusal_unless_granted)
        monkeypatch.setattr(runtime_module, "_RUNTIME", None)

    return install


def variables_as_deployed(env: dict[str, str]) -> dict[str, str]:
    """The environment the synthesized function has: the shared variables, and the LinkedIn function's own names from the grants file (a name this test knows no value for gets a stand-in)."""
    from .runtime_test import environment as shared_environment

    shared = {**shared_environment(env["EMAIL_QUEUE_URL"]), "LINKEDIN_QUEUE_URL": env["LINKEDIN_QUEUE_URL"], "X_QUEUE_URL": env["EMAIL_QUEUE_URL"]}
    own = {name: env.get(name, f"stand-in-for-{name}") for name in GRANTS["environmentNamesBeyondTheRouters"]}
    return {**shared, **own}


def start_as_deployed(monkeypatch: pytest.MonkeyPatch, env: dict[str, str], install_role) -> None:
    for name, value in variables_as_deployed(env).items():
        monkeypatch.setenv(name, value)
    install_role()


def test_the_linkedin_handler_starts_and_takes_an_empty_batch_with_only_its_granted_access(aws: None, monkeypatch: pytest.MonkeyPatch, role_of_the_linkedin_function) -> None:  # noqa: F811
    env = prepare("dry_run")
    fake_http_holder = build(monkeypatch, env)[1]
    start_as_deployed(monkeypatch, env, role_of_the_linkedin_function)
    assert notifications_handler.linkedin({"Records": []}) == {"batchItemFailures": []}
    assert fake_http_holder.created_posts == []


def test_the_linkedin_handler_runs_a_dry_run_post_with_only_its_granted_access(aws: None, monkeypatch: pytest.MonkeyPatch, role_of_the_linkedin_function) -> None:  # noqa: F811
    env = prepare("dry_run")
    rt, fake = build(monkeypatch, env)
    submit(rt)
    (message,) = receive(env["LINKEDIN_QUEUE_URL"])
    start_as_deployed(monkeypatch, env, role_of_the_linkedin_function)
    assert notifications_handler.linkedin({"Records": [{"messageId": "1", "body": json.dumps(message)}]}) == {"batchItemFailures": []}
    assert fake.created_posts == []
