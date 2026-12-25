from __future__ import annotations

import contextlib
import io
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT, REPO_ROOT / "procedures/newsroom/tests"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.operator_errors import GraphQLTimeoutError  # noqa: E402
from papyrus_content.page_refresh import cli as refresh_cli  # noqa: E402
from papyrus_content.page_refresh import service as refresh_service  # noqa: E402
from papyrus_content.projection.engine import ProjectionReport  # noqa: E402
from papyrus_content.projection.publish_jobs import DONE, FAILED, QUEUED  # noqa: E402
from procedures.newsroom.tests import test_rerender_jobs as support  # noqa: E402

WAIT_THAT_ENDS_AT_ONCE = "0.01"   # for the job that never finishes: the wait must run out, however fast or slow the machine is
WAIT_THAT_THE_JOB_BEATS = "60"    # for a job that ends after a few answers: the wait must outlast them on a machine under heavy load
FLAGS = ["--story", support.LINEAGE, "--no-invalidate"]


def run_command(context, flags: list[str]) -> None:
    out, err = io.StringIO(), io.StringIO()
    code = 0
    with mock.patch("papyrus_content.user_auth_mode.user_auth_requested", return_value=True), \
            mock.patch("papyrus_content.graphql_authoring.create_authoring_client", return_value=(context.newsroom, {})), \
            mock.patch("papyrus_content.projection_trigger.JOB_POLL_SECONDS", 0.001), \
            mock.patch.dict("os.environ", {"PAPYRUS_PROJECTION_TIMEOUT_SECONDS": getattr(context, "wait_seconds", WAIT_THAT_ENDS_AT_ONCE)}), \
            contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            refresh_cli.content_rerender(flags)
        except SystemExit as stop:
            code = stop.code
    context.exit_code, context.out, context.err = code, out.getvalue(), err.getvalue()


# ------------------------------------------------------------------ the command


@given("a re-render that is still running when the command first asks and done a moment later")
def step_slow_then_done(context) -> None:
    context.wait_seconds = WAIT_THAT_THE_JOB_BEATS
    context.newsroom = support.Newsroom(support.scripted(support.RUNNING, support.RUNNING, support.DONE_JOB))


@given("a re-render that keeps running past the command's wait")
def step_never_done(context) -> None:
    context.newsroom = support.Newsroom(support.scripted(support.RUNNING))


@given("a re-render that has finished")
def step_finished(context) -> None:
    context.newsroom = support.Newsroom(support.scripted(support.DONE_JOB))


@given('a re-render whose job fails with the reason "{reason}"')
def step_failed(context, reason: str) -> None:
    job = {"state": "failed", "rendered": {"ok": False, "count": 0, "errors": [reason]}, "error": reason}
    context.wait_seconds = WAIT_THAT_THE_JOB_BEATS
    context.newsroom = support.Newsroom(support.scripted(support.RUNNING, job))


@given("a newsroom that does not answer the request to start the re-render")
def step_no_answer(context) -> None:
    context.newsroom = support.Newsroom(lambda payload: GraphQLTimeoutError("The read operation timed out"))


@when("the editor re-renders the Story with no purge")
def step_rerender(context) -> None:
    run_command(context, FLAGS)


@when("the editor asks how the re-render of the Story stands")
def step_status(context) -> None:
    run_command(context, [*FLAGS, "--status"])


@then("the re-render command exits with code {code:d}")
def step_exit(context, code: int) -> None:
    assert context.exit_code == code, (context.exit_code, context.out, context.err)


@then("the command says the re-render wrote {count:d} pages")
def step_wrote(context, count: int) -> None:
    assert f"re-render: ok, wrote {count} pages" in context.out, context.out


@then("the command asked about the job until it was done")
def step_polled(context) -> None:
    asked = [entry for entry in context.newsroom.inputs if entry.get("jobStatus")]
    assert len(asked) == 3 and not any(entry.get("async") for entry in asked), context.newsroom.inputs
    assert context.newsroom.inputs[0]["async"] is True, context.newsroom.inputs


@then("the command says the re-render is still running and not failed")
def step_running(context) -> None:
    assert "STILL RUNNING, not failed" in context.out and "did not finish" not in context.err, (context.out, context.err)


@then("the command names the command that checks on it")
def step_check(context) -> None:
    assert "papyrus system pages rerender --story item-big --no-invalidate --status" in context.out, context.out


@then('the command says the re-render failed with the reason "{reason}"')
def step_failed_reason(context, reason: str) -> None:
    assert "FAILED" in context.out and f"error: {reason}" in context.out, context.out


@then("the command says the outcome is not known and not failed")
def step_unknown(context) -> None:
    assert "OUTCOME NOT KNOWN, not failed" in context.out, context.out


# ------------------------------------------------------------------ the server


def server(context):
    if getattr(context, "server_case", None) is None:
        case = support.ServerJobTest("test_an_async_story_rerender_answers_with_a_job_and_renders_nothing_itself")
        case.setUp()
        context.add_cleanup(case.tearDown)
        context.server_case = case
    return context.server_case


@given("a site that keeps job records")
def step_site(context) -> None:
    server(context)


@when("the editor asks the newsroom to re-render the Story in the background")
@given("the editor asked the newsroom to re-render the Story in the background")
def step_background(context) -> None:
    context.answer = server(context).ask(**support.request(**{"async": True}))


@then("the answer names a job that is queued")
def step_queued(context) -> None:
    assert context.answer["job"]["jobId"] and context.answer["job"]["state"] == QUEUED, context.answer


@then("nothing was rendered inside the call")
def step_nothing_rendered(context) -> None:
    assert [call["dry_run"] for call in server(context).service.calls] == [True], server(context).service.calls


@then("the same request again joins that job")
def step_joins(context) -> None:
    again = server(context).ask(**support.request(**{"async": True}))
    assert again["job"]["joined"] and again["job"]["jobId"] == context.answer["job"]["jobId"], again


@when("the scheduled re-render runs")
def step_runs(context) -> None:
    support.handler.handler({"projectionTask": server(context).scheduled[0]}, None)


@when('the scheduled re-render runs and the render fails with "{reason}"')
def step_runs_failing(context, reason: str) -> None:
    case = server(context)
    case.service.outcome = {**support.BROKEN, "rendered": {**support.BROKEN["rendered"], "errors": [reason]}}
    try:
        support.handler.handler({"projectionTask": case.scheduled[0]}, None)
    except support.handler.ProjectionTaskFailed:
        pass   # the task fails so that Lambda retries it; the job already says how it ended


def job_status(context) -> dict:
    return server(context).ask(operation="site_rerender_pages", jobStatus=True, jobKey=context.answer["jobKey"])["job"]


@then("asking for the job's status says it is done and that it wrote {count:d} pages")
def step_status_done(context, count: int) -> None:
    status = job_status(context)
    assert status["state"] == DONE and status["rendered"]["count"] == count, status


@then('asking for the job\'s status says it failed with the reason "{reason}"')
def step_status_failed(context, reason: str) -> None:
    status = job_status(context)
    assert status["state"] == FAILED and status["error"] == reason, status


@given("the editor asked the newsroom to re-render the whole site in the background")
def step_whole_site(context) -> None:
    context.answer = server(context).whole_site()


@then("the re-render wrote the listing pages itself and not the whole site")
def step_listings_only(context) -> None:
    scopes = [call["scope"] for call in server(context).service.calls if not call["dry_run"]]
    assert scopes == ["indexes"], scopes


@then("the item pages were queued as the pass that goes on in parts")
def step_pass_queued(context) -> None:
    assert [task["task"] for task in server(context).scheduled[1:]] == ["item-pages"], server(context).scheduled


@then("asking for the job's status says it is still queued")
def step_still_queued(context) -> None:
    assert job_status(context)["state"] == QUEUED, job_status(context)


@when("the item-pages pass finishes after writing {count:d} pages")
def step_pass_done(context, count: int) -> None:
    case = server(context)
    job_id = case.scheduled[1]["jobId"]
    case.jobs.start(support.handler.ITEM_PAGES_JOB, job_id)
    case.jobs.finish(support.handler.ITEM_PAGES_JOB, job_id, ok=True, outcome={"written": count})


@given("a site with two planned pages and the real re-render guard")
def step_real_guard(context) -> None:
    case = server(context)
    projection = SimpleNamespace(
        source=SimpleNamespace(site_index=lambda: SimpleNamespace(items=[object()])),
        projector=SimpleNamespace(
            item_page_paths=lambda _item: ["articles/example/index.html"],
            index_page_keys=lambda _site: ["index.html"],
            listing_inputs=lambda _site: {},
        ),
    )
    context.edge = mock.Mock()
    context.render = mock.Mock(return_value=ProjectionReport(written=["index.html"]))
    case.patches.extend([
        mock.patch.object(support.handler, "refresh_service", return_value=refresh_service.RefreshService(
            distribution_id="fixture", context=lambda: projection, cloudfront=context.edge,
        )),
        mock.patch.object(refresh_service, "run_rerender", context.render),
    ])
    for patcher in case.patches[-2:]:
        patcher.start()


def run_operator_cli(context, mode: str) -> None:
    # Only the AWS transport is replaced: CLI parsing, handler dispatch, the
    # planning service and the durable job records below all actually run.
    captured = io.StringIO()
    context.operator_inputs = []

    def invoke(**request):
        payload = json.loads(request["Payload"])
        context.operator_inputs.append(payload["refreshSitePages"])
        answer = support.handler.handler(payload, None)
        return {"Payload": io.BytesIO(json.dumps(answer).encode())}

    with (
        mock.patch("papyrus_content.user_auth_mode.user_auth_requested", return_value=False),
        mock.patch("papyrus_content.graphql_authoring.create_authoring_client", return_value=(object(), {})),
        mock.patch("boto3.client", return_value=mock.Mock(invoke=invoke)),
        mock.patch.dict("os.environ", {
            "PAPYRUS_CONTENT_ACTIONS_FUNCTION": "local-fixture",
            "PAPYRUS_PROJECTION_TIMEOUT_SECONDS": "0.01",
        }),
        contextlib.redirect_stdout(captured),
    ):
        try:
            refresh_cli.content_rerender(["--all", "--no-invalidate", mode, "--json"])
        except SystemExit as stop:
            context.exit_code = stop.code
        else:
            context.exit_code = 0
    context.answer = json.loads(captured.getvalue())


@when("the operator runs a whole-site re-render with no purge as a dry run")
def step_operator_plan(context) -> None:
    run_operator_cli(context, "--dry-run")


@then("the dry run lists the two pages it would write")
def step_preview_pages(context) -> None:
    assert context.exit_code == 0, context.answer
    assert context.answer["dryRun"], context.answer
    assert context.answer["rendered"]["wouldWrite"] == ["articles/example/index.html", "index.html"], context.answer
    assert context.answer["invalidation"]["paths"] == [], context.answer


@then("no pages were rendered, purged or queued")
def step_preview_no_writes(context) -> None:
    assert len(context.operator_inputs) == 1, context.operator_inputs
    context.render.assert_not_called()
    context.edge.create_invalidation.assert_not_called()
    assert not server(context).scheduled, server(context).scheduled


@when("the operator confirms a whole-site re-render with no purge")
def step_operator_confirm(context) -> None:
    run_operator_cli(context, "--run")


@then("the command reports a queued re-render without writing pages in its first call")
def step_operator_queued(context) -> None:
    assert context.exit_code == 5 and context.answer["status"] == "still-running", context.answer
    assert context.answer["job"]["state"] == QUEUED, context.answer
    assert context.operator_inputs[0]["async"] and not context.operator_inputs[0]["invalidate"], context.operator_inputs
    context.render.assert_not_called()
    context.edge.create_invalidation.assert_not_called()
    assert [task["task"] for task in server(context).scheduled] == ["page-refresh-rerender"], server(context).scheduled


@then("only the listing pages were rendered and the item-pages pass was queued without a purge")
def step_operator_queued_item_pages(context) -> None:
    tasks = server(context).scheduled
    assert [task["task"] for task in tasks] == ["page-refresh-rerender", "item-pages"], tasks
    assert not tasks[0]["invalidate"], tasks
    assert [call.args[1] for call in context.render.call_args_list] == ["indexes"], context.render.call_args_list
    assert tasks[1]["jobId"] == server(context).jobs.status(support.handler.ITEM_PAGES_JOB)["jobId"], tasks
    context.edge.create_invalidation.assert_not_called()


@when("the operator command invokes the content-actions function")
def step_operator(context) -> None:
    import io
    from unittest import mock as _mock

    seen = {}

    def make(service, config=None, **_):
        seen["config"] = config
        return _mock.Mock(invoke=lambda **_: {"Payload": io.BytesIO(b'{"ok": true}')})

    with _mock.patch.dict("os.environ", {"PAPYRUS_CONTENT_ACTIONS_FUNCTION": "fn"}), _mock.patch("boto3.client", side_effect=make):
        refresh_cli.run_operator("site_rerender_pages", {"scope": "all"})
    context.invoke_config = seen["config"]


@then("the invocation is made without a client retry")
def step_no_retry(context) -> None:
    assert context.invoke_config.retries["max_attempts"] == 0, context.invoke_config.retries


# ------------------------------------------------------------------ the link command's re-render


@when("a link between two Stories is saved and their pages are re-rendered")
def step_link(context) -> None:
    from papyrus_content.story_link_operations import link_stories
    from procedures.newsroom.tests.test_story_links import site as link_site

    client = link_site()
    context.link_client = client
    clock = support.Clock()
    original = refresh_cli.rerender_with_job
    with mock.patch.object(refresh_cli, "run_signed_in", side_effect=lambda _client, name, arguments: support._signed(context.newsroom, name, arguments)), \
            mock.patch.object(refresh_cli, "rerender_with_job", side_effect=lambda *a, **k: original(*a, sleep=clock.sleep, clock=clock, **k)), \
            mock.patch.dict("os.environ", {"PAPYRUS_PROJECTION_TIMEOUT_SECONDS": "10"}):
        # The link command runs on the site now; the agent tool keeps the job-following re-render that this scenario is about.
        try:
            done = link_stories(client, {"story": "big", "see_also_stories": ["post-1"]}, actor="Grace Editor")
            context.link_failure = None
        except Exception as error:  # noqa: BLE001
            done, context.link_failure = {}, error
    context.link_out = "".join(f"rerender\t{row['lineageId']}\tno purge\t{row['status']}\n" for row in done.get("rerendered") or [])
    context.link_err = "\n".join(done.get("rerenderWarnings") or [])


@then("the link stays saved")
def step_link_saved(context) -> None:
    assert context.link_failure is None, context.link_err
    assert len(context.link_client.tables["SemanticRelation"]) == 1


@then("the warning says the re-render is not confirmed and is not a failure")
def step_link_warning(context) -> None:
    assert "has not been confirmed" in context.link_err and "not a failure" in context.link_err, context.link_err
    assert "\trunning" in context.link_out, context.link_out


@then("the warning names the command that checks on it")
def step_link_check(context) -> None:
    assert "papyrus system pages rerender --story item-big --no-invalidate --status" in context.link_err, context.link_err
