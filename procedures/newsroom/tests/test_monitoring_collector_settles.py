"""The decision collector: a finished job is recorded once and never asked about again, a poll that learned nothing writes nothing, and the
scheduled collect asks only about overdue jobs, backing off per job on the small pointer row."""
from copy import deepcopy

import pytest

from papyrus_content import monitoring_router as mr
from test_monitoring_router import (
    LATE, PUBS, bell, combined_setup, posted_three, routing_of, run_with, setup_router, go, table, table3)

RECONCILE = (409, {"code": "reconciliation_required"})
REFUSED = (409, {"status": "failed", "code": "source_refused"})
DAY = 86400


def route_of(table, n):
    return table.items[("MONITOR#hn", f"ROUTE#{n}#000001")]


def pointer_of(table, job):
    return table.items[("MONITOR#hn", f"JOB#{job}")]


def hold(table):
    table.items[("MONITOR#hn", "CONFIG#router")]["decisions"] = "hold"


def lab_asks(cyclotron):
    return len(cyclotron.combined_calls) + len([c for c in cyclotron.calls if c[0] == "GET"])


def clear_calls(cyclotron):
    cyclotron.combined_calls.clear()
    cyclotron.calls.clear()


def writes_to(table):
    """Every sort key the router writes from now on, in order."""
    log, original = [], table.put_item

    def put_item(Item, **kwargs):
        log.append(Item["sk"])
        return original(Item, **kwargs)
    table.put_item = put_item
    return log


def held_with_two_kinds_of_job(table3):
    """Story 101 holds a combined job; story 102 holds one job per publication (posted through the per-publication endpoint); 103 a combined job.
    The monitor is then held."""
    store, cyclotron = posted_three(table3)
    route = route_of(table3, 102)
    job = route.pop("combinedJob")
    route["jobs"] = {pub: {"requestId": "r-" + pub, "postedAt": job["postedAt"], "jobId": f"pjob-{pub}", "via": mr.VIA_PUBLICATION} for pub in PUBS}
    for pub in PUBS:   # their pointers, as the router writes them when it posts
        mr.RouterStore.put_any(store, "hn", mr.job_pointer("hn", f"pjob-{pub}", table3.items[("MONITOR#hn", "DISC#102#000001")], 2000, 2000 + mr.DECISION_OVERDUE_SECONDS))
    del table3.items[("MONITOR#hn", "JOB#cjob-1")]
    hold(table3)
    clear_calls(cyclotron)
    return store, cyclotron


# --- a finished job is recorded once and never asked about again -------------------------------------

def test_held_jobs_that_ended_are_recorded_once_and_never_asked_again(table3):
    store, cyclotron = held_with_two_kinds_of_job(table3)
    cyclotron.combined_poll_override = RECONCILE
    cyclotron.poll_override = {pub: REFUSED for pub in PUBS}
    first = run_with(table3, store, cyclotron, now=LATE, task="collect")
    assert lab_asks(cyclotron) > 0
    assert first["counts"]["refused"] == 3 and first["counts"]["examined"] == 3 and first["counts"]["awaiting"] == 0
    assert set(routing_of(table3).values()) == {"refused"}
    clear_calls(cyclotron)
    second = run_with(table3, store, cyclotron, now=LATE + 120, task="collect")
    assert lab_asks(cyclotron) == 0 and second["counts"]["examined"] == 0
    third = run_with(table3, store, cyclotron, now=LATE + 10 * DAY, task="collect")
    assert lab_asks(cyclotron) == 0 and third["counts"]["examined"] == 0


def test_a_held_route_ends_refused_with_the_labs_code_and_keeps_the_job_it_ended(table3):
    store, cyclotron = held_with_two_kinds_of_job(table3)
    cyclotron.combined_poll_override = RECONCILE
    cyclotron.poll_override = {pub: REFUSED for pub in PUBS}
    run_with(table3, store, cyclotron, now=LATE, task="collect")
    combined = route_of(table3, 101)
    assert combined["final"]["routing"] == "refused" and "reconciliation_required" in combined["final"]["reason"]
    assert combined["combinedJob"]["ended"] == {"code": "reconciliation_required", "at": mr._iso(LATE)} and "checked" not in combined["combinedJob"]
    per_pub = route_of(table3, 102)
    assert per_pub["final"]["routing"] == "refused" and "source_refused" in per_pub["final"]["reason"]
    assert all(job["ended"]["code"] == "source_refused" and "checked" not in job for job in per_pub["jobs"].values())
    assert "attempt" not in combined and "attempt" not in per_pub     # nothing was dropped to be re-posted: the job is the record
    for job in ("cjob-0", "cjob-2", *(f"pjob-{pub}" for pub in PUBS)):
        assert "gsi1pk" not in pointer_of(table3, job)               # out of the due index


def test_a_job_that_two_publications_share_is_asked_about_once_when_it_ended(table3):
    store, cyclotron = held_with_two_kinds_of_job(table3)
    for job in route_of(table3, 102)["jobs"].values():
        job["via"] = mr.VIA_DECISIONS
        job["jobId"] = "cjob-shared"
    mr.RouterStore.put_any(store, "hn", mr.job_pointer("hn", "cjob-shared", table3.items[("MONITOR#hn", "DISC#102#000001")], 2000, 2000 + mr.DECISION_OVERDUE_SECONDS))
    cyclotron.combined_poll_override = RECONCILE
    run_with(table3, store, cyclotron, now=LATE, task="collect")
    asked = [c[1] for c in cyclotron.combined_calls if c[0] == "GET"]
    assert asked.count("/machine/decisions/cjob-shared") == 1 and route_of(table3, 102)["final"]["routing"] == "refused"


def test_a_late_bell_for_an_ended_job_finds_nothing_to_deliver(table3):
    store, cyclotron = held_with_two_kinds_of_job(table3)
    cyclotron.combined_poll_override = RECONCILE
    run_with(table3, store, cyclotron, now=LATE, task="collect")
    clear_calls(cyclotron)
    from test_monitoring_router import bell
    assert bell(table3, store, cyclotron, "cjob-0", now=LATE + 5)["collected"] == {"hn": "settled"}
    assert lab_asks(cyclotron) == 0


def test_a_failed_job_of_a_live_monitor_is_dropped_for_the_next_route_pass_and_not_asked_again(table3):
    store, cyclotron = posted_three(table3)
    cyclotron.combined_poll_override = (409, {"status": "failed", "code": "provider_failed"})
    first = run_with(table3, store, cyclotron, now=LATE, task="collect")
    assert first["counts"]["refused"] == 0 and all("combinedJob" not in route_of(table3, n) and route_of(table3, n)["attempt"] == 1 for n in (101, 102, 103))
    assert set(routing_of(table3).values()) == {"collected"}          # still collected: the route pass posts them again
    assert not [k for k, v in table3.items.items() if k[1].startswith("JOB#") and "gsi1pk" in v]
    clear_calls(cyclotron)
    run_with(table3, store, cyclotron, now=LATE + 120, task="collect")
    assert lab_asks(cyclotron) == 0


# --- no write without a change --------------------------------------------------------------------------

def test_saving_a_route_that_is_the_row_as_read_writes_nothing(table3):
    store, cyclotron = posted_three(table3)
    router = mr.Router(store, mr.validate_router_config(table3.items[("MONITOR#hn", "CONFIG#router")]), monitor_id="hn", now=LATE, run_id="r",
                       cyclotron=None, appsync=lambda e: object(), deliver=None, context_receipt=lambda c, p: {})
    disc = table3.items[("MONITOR#hn", "DISC#101#000001")]
    route, log = router.get_route(disc), writes_to(table3)
    router.save(route)
    assert log == []                                                  # unchanged: no write
    route["attempt"] = 1
    router.save(route)
    router.save(route)
    assert log == [route["sk"]]                                       # changed: written once, then it is the row as written
    router.save(route, force=True)
    assert log == [route["sk"]] * 2                                   # a write that records a job before it is sent is never skipped
    assert router.get_route({"sourceId": "nothing", "revision": 1, "fingerprint": "f"})["sk"] == "ROUTE#nothing#000001"


def test_a_poll_that_gets_the_same_pending_answer_does_not_rewrite_the_route(table3):
    store, cyclotron = posted_three(table3)
    cyclotron.polls_needed = 10_000
    log = writes_to(table3)
    run_with(table3, store, cyclotron, now=LATE, task="collect")
    assert lab_asks(cyclotron) == 3
    assert not [sk for sk in log if sk.startswith("ROUTE#")]                         # three polls, no route written
    assert sorted(sk for sk in log if sk.startswith("JOB#")) == ["JOB#cjob-0", "JOB#cjob-1", "JOB#cjob-2"]   # only the small pointers moved
    assert not [sk for sk in log if sk.startswith("DISC#")]


def test_a_poll_that_learns_something_is_written(table3):
    store, cyclotron = posted_three(table3)
    log = writes_to(table3)
    run_with(table3, store, cyclotron, now=LATE, task="collect")
    assert {"ROUTE#101#000001", "ROUTE#102#000001", "ROUTE#103#000001"} <= set(log)  # a decision arrived: the routes changed


def test_the_write_that_records_a_job_before_it_is_sent_is_still_made(table3):
    store, cyclotron = combined_setup(table3)
    cyclotron.polls_needed = 10_000
    log = writes_to(table3)
    run_with(table3, store, cyclotron, now=2000)
    first = [sk for sk in log if sk.startswith("ROUTE#101")]
    assert len(first) >= 2 and log.index("ROUTE#101#000001") < log.index("JOB#cjob-0")   # the route is written (before and after the POST), the pointer after


# --- the scheduled collect asks only about overdue jobs, and backs off per job ---------------------------------

def test_the_collect_asks_nothing_about_jobs_that_are_not_overdue_and_reads_no_route(table3):
    store, cyclotron = posted_three(table3)
    reads = []
    original = store.get_any
    store.get_any = lambda monitor, sk: reads.append(sk) or original(monitor, sk)
    result = run_with(table3, store, cyclotron, now=2000 + mr.DECISION_OVERDUE_SECONDS - 1, task="collect")
    assert lab_asks(cyclotron) == 0 and result["counts"]["examined"] == 0
    assert not [sk for sk in reads if sk.startswith(("ROUTE#", "DISC#", "JOB#"))]      # nothing due: no route, discovery or pointer was read
    partitions = [v for k, v in table3.items.items() if v.get("gsi1pk") == "ROUTING#hn#collected"]
    assert len(partitions) == 3                                                         # and the collected partition was not what it looked at


def test_the_collect_asks_about_a_job_once_it_is_overdue(table3):
    store, cyclotron = posted_three(table3)
    cyclotron.combined_calls.clear()
    result = run_with(table3, store, cyclotron, now=2000 + mr.DECISION_OVERDUE_SECONDS, task="collect")
    assert result["counts"]["examined"] == 3 and set(routing_of(table3).values()) == {"routed"}


def test_a_stuck_job_costs_a_handful_of_questions_a_day_and_no_route_writes(table):
    store, cyclotron = combined_setup(table)
    cyclotron.polls_needed = 10**9
    run_with(table, store, cyclotron, now=2000)
    clear_calls(cyclotron)
    log, asks = writes_to(table), []
    for minute in range(2, 24 * 60 + 1, 2):                      # the 2-minute schedule, for a day
        run_with(table, store, cyclotron, now=2000 + minute * 60, task="collect")
        asks.append(lab_asks(cyclotron))
    assert lab_asks(cyclotron) == 9                              # 10, 20, 40, 80, 160, 320, 640, 1000 and 1360 minutes after the post
    assert not [sk for sk in log if sk.startswith("ROUTE#")] and log.count("JOB#cjob-0") == 9
    assert [asks[i] - asks[i - 1] for i in range(1, len(asks)) if asks[i] != asks[i - 1]] == [1] * 9
    pointer = pointer_of(table, "cjob-0")
    assert int(pointer["nextPollAt"]) - (2000 + 1360 * 60) == mr.POLL_BACKOFF_MAX    # the wait stops doubling at the cap
    assert "gsi1pk" in pointer


def test_a_stuck_job_after_the_first_day_costs_four_questions_a_day(table):
    store, cyclotron = combined_setup(table)
    cyclotron.polls_needed = 10**9
    run_with(table, store, cyclotron, now=2000)
    clear_calls(cyclotron)
    now = 2000
    while now < 2000 + 3 * DAY:                                    # step from one due time to the next: nothing else would ask
        run_with(table, store, cyclotron, now=now, task="collect")
        now = max(now + 120, int(pointer_of(table, "cjob-0")["nextPollAt"]))
    assert lab_asks(cyclotron) == 9 + 4 + 4                        # nine in the first day, one every six hours after


# --- a job that never finishes is given up ------------------------------------------------------------------

GIVE_UP = 2000 + mr.DECISION_GIVE_UP_SECONDS   # the jobs of these tests were posted at 2000


def stuck_three(table3):
    """Three stories whose jobs the lab never finishes, last asked about one second before the give-up deadline (and so pushed out past it)."""
    store, cyclotron = combined_setup(table3)
    cyclotron.polls_needed = 10**9
    run_with(table3, store, cyclotron, now=2000)
    run_with(table3, store, cyclotron, now=GIVE_UP - 1, task="collect")
    assert set(routing_of(table3).values()) == {"collected"}   # one second before the deadline they are still waiting
    clear_calls(cyclotron)
    return store, cyclotron


def test_a_job_pending_past_its_give_up_deadline_ends_undecided_with_the_reason_and_is_not_asked_again(table3):
    store, cyclotron = stuck_three(table3)
    due = int(pointer_of(table3, "cjob-0")["nextPollAt"])
    result = run_with(table3, store, cyclotron, now=due, task="collect")
    assert lab_asks(cyclotron) == 0                               # given up without another question
    assert result["counts"]["undecided"] == 3 and set(routing_of(table3).values()) == {"undecided"}
    for n, job in ((101, "cjob-0"), (102, "cjob-1"), (103, "cjob-2")):
        route = route_of(table3, n)
        assert route["final"]["routing"] == "undecided" and job in route["final"]["reason"] and "3 days" in route["final"]["reason"]
        assert route["combinedJob"]["jobId"] == job               # the job stays recorded for a late bell
        assert "gsi1pk" not in pointer_of(table3, job) and pointer_of(table3, job)["routeSk"] == route["sk"]   # out of the due index, still there
    for later in (due + 120, due + DAY, due + 20 * DAY):
        assert run_with(table3, store, cyclotron, now=later, task="collect")["counts"]["examined"] == 0
        assert run_with(table3, store, cyclotron, now=later, task="route")["counts"]["examined"] == 0
    assert lab_asks(cyclotron) == 0


def test_a_late_bell_still_delivers_a_job_that_was_given_up(table3):
    store, cyclotron = stuck_three(table3)
    run_with(table3, store, cyclotron, now=int(pointer_of(table3, "cjob-0")["nextPollAt"]), task="collect")
    cyclotron.polls_needed = 0                                     # the lab finally finishes and rings
    outcome = bell(table3, store, cyclotron, "cjob-0", now=GIVE_UP + 2 * DAY)
    assert outcome["collected"]["hn"] == "checked"
    assert routing_of(table3)["DISC#101#000001"] == "routed" and "final" not in route_of(table3, 101)
    assert routing_of(table3)["DISC#102#000001"] == "undecided"   # only the rung job's story


def test_jobs_pushed_out_by_a_check_are_not_asked_about_again_until_their_wait_is_over(table3):
    store, cyclotron = posted_three(table3)
    cyclotron.polls_needed = 10**9
    run_with(table3, store, cyclotron, now=LATE, task="collect")
    clear_calls(cyclotron)
    result = run_with(table3, store, cyclotron, now=LATE + 120, task="collect")
    assert lab_asks(cyclotron) == 0 and result["counts"]["examined"] == 0


# --- pointers made before the due index existed ---------------------------------------------------------------

def test_the_backfill_gives_older_pointers_their_place_in_the_due_index_once(table3):
    store, cyclotron = posted_three(table3)
    for key in [k for k in table3.items if k[1].startswith("JOB#")]:
        row = table3.items[key]
        for field in ("gsi1pk", "gsi1sk", "nextPollAt", "pollBackoffs"):
            row.pop(field)                                          # as written by the code before the due index
    assert run_with(table3, store, cyclotron, now=LATE, task="collect")["counts"]["examined"] == 0   # not in the index: a collect cannot find them
    first = run_with(table3, store, cyclotron, now=LATE, task="backfill-job-pointers")
    assert (first["written"], first["indexed"], first["alreadyThere"]) == (0, 3, 0)
    before = deepcopy(table3.items)
    second = run_with(table3, store, cyclotron, now=LATE + 5, task="backfill-job-pointers")
    assert (second["written"], second["indexed"], second["alreadyThere"]) == (0, 0, 3) and table3.items == before
    assert run_with(table3, store, cyclotron, now=LATE + 10, task="collect")["counts"]["examined"] == 3
