"""The queue worker's failure comment on a pull request (infra/pipeline/ci_failure_comment.py), with GitHub and the suite replaced by fakes."""
import tempfile
from pathlib import Path

from behave import given, when, then

from ci_worker_steps import FakeRepo, FakeRunner, Clock, REPO, all_pass, make_worker  # noqa: E402
import ci_failure_comment  # noqa: E402
import ci_queue  # noqa: E402

UNIT = "procedures/newsroom/tests/test_sample.py::test_a_thing_is_done - AssertionError: expected 1 but found 2"
BEHAVE_HEAD = "  Scenario: A new thing is seen   # features_backend/sample/sample.feature:7"


def write_logs(directory: Path) -> None:
    (directory / "python-unit.log").write_text(f"..F\nFAILED {UNIT}\n1 failed, 3 passed\n")
    (directory / "python-behave.log").write_text(
        f"{BEHAVE_HEAD}\n    Then it is seen\n      ASSERT FAILED: nothing seen\n\nFailing scenarios:\n  features_backend/sample/sample.feature:7  A new thing is seen\n\n1 feature failed\n")
    (directory / "ts-test.log").write_text(
        "AssertionError [ERR_ASSERTION]: browser stayed open\n✖ scripts/test-sample.ts (2538ms)\n✖ failing tests:\n\ntest at scripts/test-sample.ts:1:1\n✖ scripts/test-sample.ts (2538ms)\n")
    (directory / "ci-local.log").write_text("total wall clock 100s; peak 1-minute load 71.8 on 10 cores\n")


class CommentingRepo(FakeRepo):
    def __init__(self, clock):
        super().__init__(clock)
        self.comments, self.refuse = {}, False

    def get_all(self, path):
        if path.startswith("issues/") and path.endswith("/comments"):
            number = int(path.split("/")[1])
            return [dict(c, id=i) for i, c in self.comments.items() if c["number"] == number]
        return super().get_all(path)

    def send(self, method, path, **fields):
        if path.startswith("issues/"):
            if self.refuse:
                raise RuntimeError("HTTP 403")
            if method == "POST":
                self.comments[len(self.comments) + 1] = {"number": int(path.split("/")[1]), "body": fields["body"]}
            else:
                self.comments[int(path.rsplit("/", 1)[1])]["body"] = fields["body"]
            return {}
        return super().send(method, path, **fields)


class LoggedRunner(FakeRunner):
    def __init__(self, report, logs):
        super().__init__(report=report)
        self.last_logs = logs


def start(context):
    context.clock = Clock()
    context.names = ci_queue.GATE_NAMES
    context.repo = CommentingRepo(context.clock)
    context.trees, context.sha = {}, {}
    context.logs = Path(tempfile.mkdtemp())
    write_logs(context.logs)
    context.sha[5] = context.repo.add_pr(5, "2026-12-12T10:00:00Z")


def failing_report():
    return all_pass(failed=("python-unit", "python-behave", "ts-test"))


def poll(context, report):
    context.runner = LoggedRunner(report, context.logs)
    context.trees = {context.sha[5]: f"{len(context.repo.comments) + 1:040x}"}
    context.worker = make_worker(context, runner=context.runner)
    context.result = context.worker.poll_once()


@given('a run that failed in all three test groups')
def failed_run(context):
    start(context)
    context.report = failing_report()


@given("the worker has already posted its summary for an earlier run")
def earlier_summary(context):
    context.repo.comments[1] = {"number": 5, "body": ci_failure_comment.MARK + "\nold"}


@given('GitHub refuses comments')
def refuses(context):
    context.repo.refuse = True


@when('the worker posts the result')
def posts(context):
    poll(context, context.report)


@when('a later run of the same pull request passes')
def later_passes(context):
    context.repo.push(5)
    context.sha[5] = context.repo.prs[5]["head"]["sha"]
    poll(context, all_pass())


def only_comment(context):
    marked = [c for c in context.repo.comments.values() if ci_failure_comment.MARK in c["body"]]
    assert len(marked) == 1, marked
    return marked[0]["body"]


@then("the pull request has one comment marked as the queue's summary")
@then("the pull request still has one comment marked as the queue's summary")
def one_comment(context):
    only_comment(context)


@then('it names the failing unit test with its first error line')
def names_unit(context):
    assert "test_a_thing_is_done - AssertionError: expected 1 but found 2" in only_comment(context)


@then('it names the failing scenario with its first error line')
def names_scenario(context):
    body = only_comment(context)
    assert "features_backend/sample/sample.feature:7" in body and "ASSERT FAILED: nothing seen" in body, body


@then('it names the failing script file with its error line')
def names_script(context):
    body = only_comment(context)
    assert "scripts/test-sample.ts" in body and "browser stayed open" in body, body


@then('it says the peak load')
def says_load(context):
    assert "71.8 on 10 cores" in only_comment(context)


@then('the one comment says the run passed')
def says_passed(context):
    assert "passed at" in only_comment(context)


@then('a pull request that never failed gets no comment')
def no_comment(context):
    start(context)
    poll(context, all_pass())
    assert not context.repo.comments, context.repo.comments


@given('a log line with a home folder, an e-mail address, a token and an account number')
def dirty_line(context):
    context.line = " ".join(["/" + "Users" + "/someone/Projects/x.py", "a@b.example", "s" + "k-abcdefghijklmnopqrstuvwx", "123456789" + "012", "token=hunter2"])


@when('the line is cleaned for the comment')
def clean(context):
    context.clean = ci_failure_comment.scrub(context.line)


@then('none of them is left')
def none_left(context):
    for text in ("someone", "a@b.example", "abcdefghijklmnopqrstuvwx", "123456789012", "hunter2"):
        assert text not in context.clean, context.clean


@then('the statuses are posted as failure')
def statuses_failed(context):
    assert any(state == "failure" for _, _, state, _ in context.repo.posted), context.repo.posted
