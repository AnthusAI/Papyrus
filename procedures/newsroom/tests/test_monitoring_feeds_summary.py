"""The feeds section answers from the settings and the status rows alone: it reads none of the four lists."""
import monitoring_view_fixture as fx
from papyrus_content import monitoring_view as mv


class CountingStore(fx.FakeViewStore):
    def __init__(self):
        super().__init__()
        self.prefixes_paged = []
        self.point_reads = 0

    def get(self, sk):
        self.point_reads += 1
        return super().get(sk)

    def page(self, prefix, limit, start=None):
        self.prefixes_paged.append(prefix)
        return super().page(prefix, limit, start)

    def decision_times(self, stop_reading_at=None):
        return [], True


def site_overview(summary_only):
    store = CountingStore()
    result = mv.monitoring_site_overview({"hn": store}, groups=["editor"], site_endpoint=fx.APP_ANTH, scope="publication",
                                         now=fx.NOW, summary_only=summary_only)
    return store, result


def test_summary_reads_no_list_page_and_far_fewer_rows():
    full_store, full = site_overview(summary_only=False)
    summary_store, summary = site_overview(summary_only=True)
    assert full_store.prefixes_paged
    assert summary_store.prefixes_paged == []
    assert summary_store.point_reads < full_store.point_reads
    assert summary["feeds"] == full["feeds"]
    assert summary["router"] == full["router"]
    assert summary["autoAccept"] == full["autoAccept"]
    assert summary["usage"] == full["usage"]
    for list_name in mv.LISTS:
        assert summary[list_name] == []


def test_decision_history_stops_when_the_time_budget_is_spent():
    pages_read = []

    class SlowTable:
        def query(self, **arguments):
            pages_read.append(arguments)
            return {"Items": [], "LastEvaluatedKey": {"pk": "p", "sk": "s"}}

    store = mv.TableViewStore(SlowTable())
    times, complete = store.decision_times(stop_reading_at=0.0)
    assert complete is False
    assert len(pages_read) == 1
    pages_read.clear()
    _, complete = store.decision_times()
    assert complete is False and len(pages_read) == mv.MAX_DECISION_PAGES
