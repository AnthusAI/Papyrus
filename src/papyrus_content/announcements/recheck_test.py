"""The facts check runs on the words a person saved, and its result belongs to that version and no other."""
from datetime import datetime, timezone

import pytest

from papyrus_content.announcements import recheck
from papyrus_content.announcements.blocked_drafts import INPUTS
from papyrus_content.announcements.deliveries import Deliveries, Plan
from papyrus_content.announcements.delivery_versions import Versions
from papyrus_content.announcements.eligibility import StoryFacts
from papyrus_content.announcements.recheck_budget import BudgetStopped
from papyrus_content.announcements.records import BLOCKED, CHECK_FAILED_CODE, READY, RecordError, blocked_reason_words
from papyrus_content.announcements.records_fakes import MemoryDeliveryFiles, RecordsBackend

NOW = "2026-12-26T13:40:00Z"
ORIGIN = "https://machines.example"
FIRST_DRAFT = "The agents wrote poems and held a wedding, but didn't break out."
CHOSEN_WORDS = "The agents held a wedding. They didn't break out: a person removed the safety monitoring."


def facts():
    return StoryFacts(lineage_id="openai-post", item_id="openai-post-v5", version_number=5, story_type="post", section=None, published=True, retired=False, stars=4,
                      title="An OpenAI employee bypassed the safety rules", dek="", summary="", body="", path="/posts/075b3ec4/openai", rated_by="ellie")


def judge_that_supports_only(sentence_beginnings):
    def judge(claim, cited, info=None):
        verdict = "supported" if any(claim.startswith(beginning) for beginning in sentence_beginnings) else "not_supported"
        return {"verdict": verdict, "quotes": [" ".join(cited.values()).split("\n")[0]] if verdict == "supported" else [], "explanation": "", "attribution_lost": False, "claim_is_only_about_source_limits": False}
    return judge


def delivery_blocked_by_its_first_draft():
    backend = RecordsBackend()
    deliveries = Deliveries(backend, MemoryDeliveryFiles(backend))
    plan = Plan(channel="x", account_id="handle-1", approval="soft", approval_policy="test", text=FIRST_DRAFT + "\n\nhttps://machines.example/posts/075b3ec4/openai", mode="automatic",
                checks=[{"name": "facts", "passed": False, "problems": [f"This claim is not in the Story: {FIRST_DRAFT}"]}, {"name": INPUTS, "passed": True, "storyVersion": 5}])
    row = deliveries.create("announcement-1", plan, release_at="2026-12-26T15:00:00Z", by="announce", now=NOW)
    return deliveries, deliveries.block_draft(row, by="announce", note="check failed", now=NOW)


class BudgetWithRoom:
    def __init__(self, stopped_with=None):
        self.stopped_with, self.set_aside_for, self.counted = stopped_with, [], []

    def clock(self):
        return datetime(2026, 12, 26, 14, 0, tzinfo=timezone.utc)

    def set_aside(self, run_id):
        if self.stopped_with:
            raise BudgetStopped(self.stopped_with)
        self.set_aside_for.append(run_id)

    def count(self, run_id, *, model_call_made):
        self.counted.append((run_id, model_call_made))


def run(deliveries, row, text, judge, budget=None):
    return recheck.recheck(deliveries, row, text, story=facts, site_origin=lambda: ORIGIN, judge=lambda: judge, budget=budget or BudgetWithRoom(), by="ryan", now=NOW)


def test_words_that_pass_take_a_delivery_blocked_by_its_first_draft_back_to_ready_under_its_review():
    deliveries, blocked = delivery_blocked_by_its_first_draft()
    saved = Versions(deliveries).save(blocked["id"], replaces=1, text=CHOSEN_WORDS, by="ryan", owner="person", now=NOW)

    done = run(deliveries, saved.row, CHOSEN_WORDS, judge_that_supports_only(["The agents held", "They didn't break out"]))

    assert (done.problems, done.unblocked, done.row["state"], done.row["blockedReason"], done.row["approval"]) == ([], True, READY, None, "soft")
    assert done.version == 2 and recheck.results_are_for_the_current_words(done.row)


def test_words_that_fail_keep_the_delivery_blocked_and_name_the_sentence_of_this_version():
    deliveries, blocked = delivery_blocked_by_its_first_draft()
    saved = Versions(deliveries).save(blocked["id"], replaces=1, text="The agents escaped to the internet.", by="ryan", owner="person", now=NOW)

    done = run(deliveries, saved.row, "The agents escaped to the internet.", judge_that_supports_only([]))

    assert done.unblocked is False and done.row["state"] == BLOCKED
    assert "The agents escaped to the internet." in blocked_reason_words(done.row)
    assert FIRST_DRAFT not in blocked_reason_words(done.row)


def test_the_result_of_an_older_version_never_stands_for_a_newer_one():
    deliveries, blocked = delivery_blocked_by_its_first_draft()
    saved = Versions(deliveries).save(blocked["id"], replaces=1, text=CHOSEN_WORDS, by="ryan", owner="person", now=NOW)

    reason = blocked_reason_words(saved.row)

    assert "ran on version 1" in reason and "version 2 has not been checked" in reason and FIRST_DRAFT not in reason
    assert not recheck.results_are_for_the_current_words(saved.row)


def test_the_link_the_post_ends_with_is_not_read_as_a_claim():
    deliveries, blocked = delivery_blocked_by_its_first_draft()
    link = "https://machines.example/posts/075b3ec4/openai"
    text = CHOSEN_WORDS + "\n\n" + link + "?utm_source=x&utm_medium=social&utm_campaign=announcement"
    saved = Versions(deliveries).save(blocked["id"], replaces=1, text=text, by="ryan", owner="person", now=NOW)

    done = run(deliveries, saved.row, text, judge_that_supports_only(["The agents held", "They didn't break out"]))

    assert done.problems == [] and done.unblocked is True


def test_only_an_x_post_is_checked():
    backend = RecordsBackend()
    deliveries = Deliveries(backend, MemoryDeliveryFiles(backend))
    row = deliveries.create("announcement-2", Plan(channel="email", account_id="list", approval="soft", approval_policy="test", text="A roundup", mode="automatic", audience=["list-1"]),
                            release_at="2026-12-26T15:00:00Z", by="assembler", now=NOW)

    with pytest.raises(RecordError, match="only the words of an X post"):
        run(deliveries, row, "A roundup", judge_that_supports_only([]))


def test_saving_words_on_a_blocked_x_delivery_runs_the_check_on_that_version_and_unblocks_it(monkeypatch):
    from papyrus_content.announcements import edit_handlers, review_handlers
    from papyrus_content.images.handlers import Caller

    deliveries, blocked = delivery_blocked_by_its_first_draft()
    monkeypatch.setattr(edit_handlers, "_publication", lambda client: "machines-on-machines")
    rechecker = review_handlers.rechecker_for(deliveries.client, deliveries, environ={"SITE_ORIGIN": ORIGIN}, story=facts, budget=BudgetWithRoom(), judge=judge_that_supports_only(["The agents held", "They didn't break out"]))

    answer = edit_handlers.draft(deliveries.client, {"delivery": blocked["id"], "replaces": 1, "text": CHOSEN_WORDS}, Caller(kind="person", subject="ryan"), None, deliveries.files,
                                 rechecker=rechecker)

    assert answer.result["checks"] == {"version": 2, "passed": True, "problems": [], "unblocked": True}
    assert deliveries.get(blocked["id"])["state"] == READY


def test_saving_words_that_fail_says_which_sentence_and_leaves_the_delivery_blocked(monkeypatch):
    from papyrus_content.announcements import edit_handlers, review_handlers
    from papyrus_content.images.handlers import Caller

    deliveries, blocked = delivery_blocked_by_its_first_draft()
    monkeypatch.setattr(edit_handlers, "_publication", lambda client: "machines-on-machines")
    rechecker = review_handlers.rechecker_for(deliveries.client, deliveries, environ={"SITE_ORIGIN": ORIGIN}, story=facts, budget=BudgetWithRoom(), judge=judge_that_supports_only([]))

    answer = edit_handlers.draft(deliveries.client, {"delivery": blocked["id"], "replaces": 1, "text": "The agents escaped."}, Caller(kind="person", subject="ryan"), None, deliveries.files,
                                 rechecker=rechecker)

    assert answer.result["checks"]["passed"] is False and answer.result["checks"]["problems"] == ["This claim is not in the Story: The agents escaped."]
    assert deliveries.get(blocked["id"])["state"] == BLOCKED


def test_a_check_the_budget_has_no_room_for_makes_no_call_and_changes_nothing():
    deliveries, blocked = delivery_blocked_by_its_first_draft()
    saved = Versions(deliveries).save(blocked["id"], replaces=1, text=CHOSEN_WORDS, by="ryan", owner="person", now=NOW)
    budget = BudgetWithRoom(stopped_with="The AI budget is spent.")
    with pytest.raises(BudgetStopped):
        run(deliveries, saved.row, CHOSEN_WORDS, judge_that_supports_only([]), budget=budget)
    assert budget.counted == []
    assert deliveries.get(blocked["id"])["state"] == "blocked"


def test_a_check_that_ran_is_set_aside_before_and_counted_after():
    deliveries, blocked = delivery_blocked_by_its_first_draft()
    saved = Versions(deliveries).save(blocked["id"], replaces=1, text=CHOSEN_WORDS, by="ryan", owner="person", now=NOW)
    budget = BudgetWithRoom()
    run(deliveries, saved.row, CHOSEN_WORDS, judge_that_supports_only(["The agents held", "They didn't break out"]), budget=budget)
    assert [run_id for run_id, made in budget.counted] == budget.set_aside_for and all(made for run_id, made in budget.counted)


def test_saving_words_at_the_budget_keeps_the_save_and_says_the_check_did_not_run(monkeypatch):
    from papyrus_content.announcements import edit_handlers, review_handlers
    from papyrus_content.images.handlers import Caller

    deliveries, blocked = delivery_blocked_by_its_first_draft()
    monkeypatch.setattr(edit_handlers, "_publication", lambda client: "machines-on-machines")
    rechecker = review_handlers.rechecker_for(deliveries.client, deliveries, environ={"SITE_ORIGIN": ORIGIN}, story=facts, budget=BudgetWithRoom(stopped_with="The AI budget is spent."),
                                              judge=judge_that_supports_only([]))

    answer = edit_handlers.draft(deliveries.client, {"delivery": blocked["id"], "replaces": 1, "text": CHOSEN_WORDS}, Caller(kind="person", subject="ryan"), None, deliveries.files,
                                 rechecker=rechecker)

    assert answer.result["status"] == "saved" and answer.result["checks"]["stopped"] == "The AI budget is spent."
    assert deliveries.get(blocked["id"])["state"] == BLOCKED


def test_a_correction_sets_its_model_call_aside_before_it_is_made_and_counts_it_after():
    from papyrus_content.announcements.recheck_budget import CountedJudge

    budget = BudgetWithRoom()
    judge = CountedJudge(budget, "run-1", lambda: "the judge")
    assert budget.set_aside_for == [] and judge.made is False
    judge.settle()
    assert budget.counted == []
    assert judge() == "the judge"
    judge.settle()
    assert budget.set_aside_for == ["run-1"] and budget.counted == [("run-1", True)]


def test_a_correction_at_the_budget_makes_no_call_and_is_refused_in_words():
    from papyrus_content.announcements.recheck_budget import CountedJudge

    judge = CountedJudge(BudgetWithRoom(stopped_with="The AI budget is spent."), "run-2", lambda: pytest.fail("the judge must not be made"))
    with pytest.raises(BudgetStopped, match="AI budget is spent"):
        judge()
    judge.settle()


from papyrus_content.announcements import recheck_budget as recheck_budget_module


@pytest.mark.parametrize("environment, ledger_site, policy_owner_read", [
    ({"PAPYRUS_TENANT_ID": "shipped"}, "shipped", "shipped"),
    ({"PAPYRUS_POLICY_OWNER": "anth-us"}, "publication:anth-us", "anth-us"),
])
def test_a_function_counts_under_the_ledger_name_of_its_site_and_reads_the_policy_under_the_owner(monkeypatch, environment, ledger_site, policy_owner_read):
    policy_reads = []

    class RecordingPolicyStore:
        def __init__(self, store):
            pass

        def read(self, owner):
            policy_reads.append(owner)
            return "the policy state"

    monkeypatch.setattr("papyrus_content.agent_policy.store.AgentPolicyStore", RecordingPolicyStore)
    monkeypatch.setattr("papyrus_content.site_store.SiteStore", lambda s3, bucket, catalogue: None)
    monkeypatch.setattr("papyrus_content.agent_policy.run_gate.SiteCatalogue", lambda client: None)
    budget = recheck_budget_module.budget_from_environment(object(), {**environment, "PAPYRUS_SITE_BUCKET": "bucket"}, table=object(), s3=object())
    assert budget.site.tenant_id == ledger_site and policy_reads == [policy_owner_read]
