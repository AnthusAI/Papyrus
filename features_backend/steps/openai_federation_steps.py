from __future__ import annotations

import io
import json
import urllib.error
from contextlib import redirect_stdout
from pathlib import Path

import yaml
from behave import given, then, when

from papyrus_content import openai_sign_in

RUNNER_TEMPLATE = Path(__file__).resolve().parents[2] / "infra" / "procedures" / "papyrus-procedure-runner.yaml"
STORED_KEY, AWS_TOKEN, ACCESS_TOKEN = "stored-key-value", "aws-identity-token-value", "openai-access-token-value"
TOKEN_LIFETIME_SECONDS = 3600


def refused_exchange(status: int, code: str) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(openai_sign_in.TOKEN_EXCHANGE_URL, status, "refused", {}, io.BytesIO(json.dumps({"error": code}).encode()))


@given("no federation parameter exists")
def no_parameter(context):
    context.federation_parameter = None


@given('the federation parameter names "{procedure_key}"')
def parameter_names(context, procedure_key):
    context.federation_parameter = json.dumps({"identityProviderId": "idp_example", "serviceAccountId": "sa_example", "procedureKeys": [procedure_key]})


@given("the federation parameter is malformed")
def parameter_malformed(context):
    context.federation_parameter = '{"identityProviderId": "idp_example"}'


@given('OpenAI refuses the exchange with {status:d} "{code}"')
def openai_refuses(context, status, code):
    context.exchange_refusal = refused_exchange(status, code)


@given("AWS refuses to issue the role's token")
def aws_refuses(context):
    context.aws_refusal = PermissionError("AccessDenied")


@when('the runner gets the OpenAI credential for "{procedure_key}"')
def get_credential(context, procedure_key):
    context.exchanges, context.stored_key_reads = [], 0
    context.credential = context.sign_in_failure = None

    def identity_token():
        if getattr(context, "aws_refusal", None):
            raise context.aws_refusal
        return AWS_TOKEN

    def exchange(body):
        context.exchanges.append(dict(body))
        if getattr(context, "exchange_refusal", None):
            raise context.exchange_refusal
        return {"access_token": ACCESS_TOKEN, "expires_in": TOKEN_LIFETIME_SECONDS}

    def read_stored_key():
        context.stored_key_reads += 1
        return STORED_KEY

    printed = io.StringIO()
    with redirect_stdout(printed):
        try:
            context.credential = openai_sign_in.openai_credential(
                {"publicationId": procedure_key.split(".")[0], "procedureKey": procedure_key}, read_stored_key,
                setting=openai_sign_in.FederationSetting(read=lambda: context.federation_parameter, now=lambda: 0.0),
                sign_in=lambda federation: openai_sign_in.federated_access_token(federation, identity_token=identity_token, exchange=exchange))
        except openai_sign_in.FederatedSignInFailed as failed:
            context.sign_in_failure = str(failed)
    context.sign_in_log = [json.loads(line) for line in printed.getvalue().splitlines()]


@then("the run uses the site's stored key")
def uses_stored_key(context):
    assert context.credential == STORED_KEY and context.stored_key_reads == 1


@then("the run uses the access token OpenAI issued")
def uses_access_token(context):
    assert context.credential == ACCESS_TOKEN


@then("OpenAI was asked for no token")
def no_exchange(context):
    assert context.exchanges == []


@then("the stored key was not read")
def stored_key_not_read(context):
    assert context.stored_key_reads == 0 and context.credential != STORED_KEY


@then('the log says the run signed in by "{mode}"')
def log_names_mode(context, mode):
    assert [line["openaiSignIn"] for line in context.sign_in_log if "openaiSignIn" in line] == [mode]


@then('the log says the run signed in by "{mode}" and how long the token lives')
def log_names_mode_and_lifetime(context, mode):
    log_names_mode(context, mode)
    assert context.sign_in_log[-1]["tokenLifetimeSeconds"] == TOKEN_LIFETIME_SECONDS


@then("no token is in the log")
def no_token_logged(context):
    assert not any(secret in json.dumps(context.sign_in_log) for secret in (ACCESS_TOKEN, AWS_TOKEN, STORED_KEY))


@then("the exchange carries the role's AWS token, the identity provider and the service account the parameter names")
def exchange_body(context):
    assert context.exchanges == [{"grant_type": "urn:ietf:params:oauth:grant-type:token-exchange", "subject_token_type": "urn:ietf:params:oauth:token-type:jwt",
                                  "subject_token": AWS_TOKEN, "identity_provider_id": "idp_example", "service_account_id": "sa_example"}]


@then('the sign-in fails and says "{words}"')
def sign_in_fails(context, words):
    assert context.credential is None and words in context.sign_in_failure, context.sign_in_failure


@then("the log warns that the federation parameter is unreadable")
def log_warns(context):
    warnings = [line for line in context.sign_in_log if line.get("openaiFederationSetting") == "unreadable"]
    assert len(warnings) == 1 and warnings[0]["parameter"] == openai_sign_in.FEDERATION_PARAMETER


def runner_role_statements() -> dict[str, dict]:
    class TemplateLoader(yaml.SafeLoader):
        pass

    TemplateLoader.add_multi_constructor("!", lambda loader, suffix, node: loader.construct_scalar(node) if isinstance(node, yaml.ScalarNode)
                                         else loader.construct_sequence(node, deep=True))
    template = yaml.load(RUNNER_TEMPLATE.read_text(encoding="utf-8"), Loader=TemplateLoader)
    return {statement["Sid"]: statement for statement in template["Resources"]["RunnerRole"]["Properties"]["Policies"][0]["PolicyDocument"]["Statement"]}


@given("the runner role that the release deploys")
def runner_template(context):
    context.runner_statements = runner_role_statements()


@then("its role may read the federation parameter and may not write it")
def may_read_parameter(context):
    naming_it = [statement for statement in context.runner_statements.values() if openai_sign_in.FEDERATION_PARAMETER in json.dumps(statement)]
    assert [statement["Action"] for statement in naming_it] == ["ssm:GetParameter"]


@then("its role may ask for an identity token only for OpenAI and for at most {seconds:d} seconds")
def may_ask_for_token(context, seconds):
    conditions = context.runner_statements["IdentityTokenForOpenAi"]["Condition"]
    assert conditions == {"ForAllValues:StringEquals": {"sts:IdentityTokenAudience": openai_sign_in.OPENAI_AUDIENCE},
                          "NumericLessThanEquals": {"sts:DurationSeconds": seconds}}
    assert openai_sign_in.AWS_IDENTITY_TOKEN_SECONDS <= seconds
