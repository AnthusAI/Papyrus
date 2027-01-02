import threading
import time

from papyrus_content.story_citation_check import SourceReading, readings_fetched_together


def test_a_source_that_outlasts_the_shared_budget_is_reported_unreachable_and_never_read():
    release_slow_source = threading.Event()

    def reader(address: str) -> SourceReading:
        if address.endswith("/slow"):
            release_slow_source.wait(timeout=5)
        return SourceReading("read", 200, address, "text of " + address)

    started = time.monotonic()
    combined = readings_fetched_together(reader, ["https://a.example/fast", "https://a.example/slow"], budget_seconds=0.3)
    elapsed = time.monotonic() - started
    release_slow_source.set()

    assert elapsed < 2
    assert combined("https://a.example/fast").outcome == "read"
    slow_reading = combined("https://a.example/slow")
    assert slow_reading.outcome == "unreachable"
    assert "no answer within" in slow_reading.detail


def test_fast_sources_are_all_read_within_the_budget():
    combined = readings_fetched_together(lambda address: SourceReading("read", 200, address, address), ["https://a.example/1", "https://a.example/2"])
    assert combined("https://a.example/1").text == "https://a.example/1"
    assert combined("https://a.example/2").text == "https://a.example/2"
