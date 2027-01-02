"""The runner closes the runs that passed their time, whoever started them (PPY-e9f21f, features_backend/agents/run-sweep.feature)."""
from __future__ import annotations

from datetime import datetime, timezone

from papyrus_content import automation_gate as ag, run_sweep
from papyrus_content.run_bodies_fakes import MemoryRunBodies

NOW = datetime(2026, 12, 15, 15, 0, tzinfo=timezone.utc).timestamp()
WINDOW = ag.expiry_seconds({})


def iso(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class RunSite(MemoryRunBodies):
    """A site backend with ProcedureRun records and the status index. It has no `list_records`: a table scan raises."""

    def __init__(self, runs):
        self.keep_run_bodies()
        self.records = {run["id"]: dict(run) for run in runs}
        self.reads, self.updates = [], []

    def list_records(self, *args, **kwargs):
        raise AssertionError("a table scan: the runs must be read through the status index")

    def list_by_index(self, index, key, *, limit=100, sort_condition=None, max_items=None, **_):
        if index != run_sweep.STARTED_INDEX:
            return super().list_by_index(index, key, limit=limit)   # a run's stored body
        self.reads.append({"index": index, "key": key, "sort": sort_condition, "max": max_items})
        rows = sorted((r for r in self.records.values() if r["runStatus"] == key and r["requestedAt"] <= sort_condition["le"]), key=lambda r: r["requestedAt"])
        return rows[:max_items] if max_items else rows

    def get_record(self, model, record_id):
        return self.records.get(record_id)

    def graphql(self, query, variables):
        assert "updateProcedureRun" in query, query
        self.updates.append(variables["input"])
        self.records[variables["input"]["id"]].update(variables["input"])
        return {"updateProcedureRun": variables["input"]}


def run(run_id, began, **fields):
    return {"id": run_id, "runStatus": "started", "procedureKey": "agent.tick", "wakeKey": f"key-{run_id}", "automationId": "auto-1",
            "requestedAt": iso(began), "startedAt": iso(began), **fields}


def sweep(site, **kwargs):
    return run_sweep.settle_expired_runs(site, now=NOW, stamp=lambda: iso(NOW), **kwargs)


def test_a_schedule_tick_run_past_its_time_is_recorded_expired_on_the_next_wake():
    site = RunSite([run("probe", NOW - 20.6 * 3600)])   # probe run 4c2126f9: started 20.6 hours ago
    assert sweep(site) == ["probe"]
    record = site.records["probe"]
    assert (record["runStatus"], record["outcome"], record["outcomeReason"]) == ("failed", "unknown", "expired")
    assert record["automationId"] == "auto-1"


def test_a_run_within_its_time_is_left_alone():
    site = RunSite([run("fresh", NOW - 60), run("grace", NOW - ag.MAX_TIMEOUT_SECONDS - ag.GRACE_SECONDS),
                    run("settling", NOW - WINDOW + 5)])
    assert sweep(site) == []
    assert site.updates == [] and all(r["runStatus"] == "started" for r in site.records.values())


def test_a_run_that_already_has_an_outcome_is_not_touched():
    site = RunSite([run("done", NOW - 5 * 3600, outcome="acted")])
    assert sweep(site) == [] and site.updates == []


def test_only_started_runs_are_read_so_a_run_waiting_for_its_budget_is_left_alone():
    site = RunSite([run("waiting", NOW - 5 * 3600, runStatus="waiting"), run("failed", NOW - 5 * 3600, runStatus="failed")])
    assert sweep(site) == [] and site.updates == []


def test_the_read_is_one_bounded_index_query_never_a_scan():
    site = RunSite([run(f"r{n}", NOW - 3600 * (10 + n)) for n in range(8)])
    assert len(sweep(site, limit=3)) == 3   # raises if the fake's list_records is called
    assert site.reads == [{"index": run_sweep.STARTED_INDEX, "key": "started", "sort": {"le": iso(NOW - WINDOW)}, "max": 3}]
    assert sorted(r for r in site.records if site.records[r]["runStatus"] == "failed") == ["r5", "r6", "r7"]   # the oldest three; the rest wait for the next wake
    assert len(sweep(site, limit=3)) == 3   # the next wake continues


def test_a_failing_read_or_close_never_raises():
    class Broken(RunSite):
        def list_by_index(self, *args, **kwargs):
            raise RuntimeError("backend down")

    assert sweep(Broken([])) == []
    site = RunSite([run("a", NOW - 9 * 3600), run("b", NOW - 8 * 3600)])
    original = site.graphql
    site.graphql = lambda q, v: (_ for _ in ()).throw(RuntimeError("refused")) if v["input"]["id"] == "a" else original(q, v)
    assert sweep(site) == ["b"]
