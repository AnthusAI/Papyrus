"""Steps for features_backend/agents/parity-jobs.feature: the real door and the real runner path over a site in memory. No network, login or AWS."""
from datetime import datetime, timezone

from behave import given, then, when

from papyrus_content import spend_ledger
from papyrus_content.job_kinds.fakes import JobSite


@given("a jobs site")
def step_jobs_site(context):
    context.jobs_site, context.jobs_refusal = JobSite(), None


@given("a jobs site with a budget of ${budget} that another job is using")
def step_jobs_site_with_budget(context, budget):
    context.jobs_site, context.jobs_refusal = JobSite(budget_usd=budget), None
    spend_ledger.reserve(context.jobs_site.ledger, tenant_id="alpha", run_id="another-run", period="month", estimate_usd="0.10", budget_usd=budget, moment=datetime.now(timezone.utc))


@given('an agent\'s run "{run_id}" on the jobs site')
def step_jobs_agents_run(context, run_id):
    context.jobs_site.world.runs[run_id] = {"id": run_id, "procedureKey": "ruling_finish", "procedureId": "ruling_finish", "tenantId": "alpha", "runStatus": "started"}


@when('a jobs editor starts the "{kind}" job')
def step_jobs_start(context, kind):
    context.jobs_answer = context.jobs_site.start(kind, {"word": "ten"})


@when('a jobs editor starts the "{kind}" job with the extra field "{field}"')
def step_jobs_start_with_field(context, kind, field):
    context.jobs_answer = context.jobs_site.start(kind, {"word": "ten", field: "x"})


@when('a jobs editor cancels the run "{run_id}"')
def step_jobs_cancel(context, run_id):
    context.jobs_answer = context.jobs_site.cancel(run_id)


@when("the jobs runner takes the wake")
def step_jobs_deliver(context):
    context.jobs_site.deliver()


@when("the jobs runner takes the wake with another site's address in it")
def step_jobs_deliver_forged(context):
    def forge(body):
        body["request"]["appsyncEndpoint"] = "https://other99.appsync-api.us-east-1.amazonaws.com/graphql"

    try:
        context.jobs_site.deliver(change=forge)
    except ValueError as error:
        context.jobs_refusal = error


@then('the jobs answer names the run "{run_id}"')
def step_jobs_answer_names(context, run_id):
    assert context.jobs_answer["ok"] and context.jobs_answer["result"]["runId"] == run_id, context.jobs_answer


@then('the jobs answer is refused as "{code}", naming "{run_id}"')
def step_jobs_refused_naming(context, code, run_id):
    assert (context.jobs_answer["error"], context.jobs_answer["runId"]) == (code, run_id), context.jobs_answer


@then('the jobs answer is refused as "{code}"')
def step_jobs_refused(context, code):
    assert context.jobs_answer["error"] == code, context.jobs_answer


@then("no jobs run was made")
def step_jobs_no_run(context):
    assert context.jobs_site.world.runs == {} and context.jobs_site.messages == []


@then('the jobs run "{run_id}" is "{status}" with the outcome "{outcome}"')
def step_jobs_run_is(context, run_id, status, outcome):
    run = context.jobs_site.read(run_id)["result"]["run"]
    assert (run["status"], run["outcome"]) == (status, outcome), run


@then('the jobs run "{run_id}" was started by "{label}"')
def step_jobs_started_by(context, run_id, label):
    assert context.jobs_site.read(run_id)["result"]["run"]["startedBy"] == label


@then('the jobs run "{run_id}" ended because "{reason}"')
def step_jobs_ended_because(context, run_id, reason):
    assert context.jobs_site.read(run_id)["result"]["run"]["outcomeReason"] == reason


@then("the jobs work was never begun")
def step_jobs_never_begun(context):
    assert context.jobs_site.worked == [], context.jobs_site.worked


@then("the jobs runner refused the wake")
def step_jobs_wake_refused(context):
    assert "not what the record of the site" in str(context.jobs_refusal), context.jobs_refusal
