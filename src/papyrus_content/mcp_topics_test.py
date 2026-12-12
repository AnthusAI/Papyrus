import pytest

from .command_runner import InvalidArgument, Principal
from .mcp_topics import StaffTopics

PRINCIPAL = Principal(kind="user", subject="editor-1", is_agent=True)


class Tools(StaffTopics):
    groups = frozenset({"editor"})
    client = object()

    def _require_staff(self, principal):
        return None

    def _reference_scope(self):
        return None


def test_fitting_is_not_available_yet_so_a_call_without_dry_run_says_so():
    with pytest.raises(InvalidArgument, match="--dry-run"):
        Tools().topics_model(PRINCIPAL, period="week")


def test_a_bad_sample_and_a_bad_period_are_refused_before_anything_is_read(monkeypatch):
    monkeypatch.setattr("papyrus_content.story_reference_list.list_time_zone", lambda *args, **kwargs: "America/New_York")
    with pytest.raises(InvalidArgument, match="sample"):
        Tools().topics_model(PRINCIPAL, period="week", sample=0, dryRun=True)
    with pytest.raises(InvalidArgument, match="not both"):
        Tools().topics_model(PRINCIPAL, period="week", fromDay="2026-01-01", toDay="2026-01-31", dryRun=True)
    with pytest.raises(InvalidArgument, match="Name the period"):
        Tools().topics_model(PRINCIPAL, dryRun=True)
    with pytest.raises(InvalidArgument, match="after it ends"):
        Tools().topics_model(PRINCIPAL, fromDay="2026-02-01", toDay="2026-01-01", dryRun=True)
