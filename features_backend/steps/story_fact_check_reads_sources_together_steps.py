import threading
import time

from behave import given, when, then

from papyrus_content.story_citation_check import SourceReading, checked_text_digest, verify_citation_check

SOURCE_COUNT = 12
SECONDS_EACH_SOURCE_TAKES = 0.05


class SlowSourcesThatCountOverlap:
    def __init__(self):
        self.lock = threading.Lock()
        self.reading_now = 0
        self.most_read_at_one_moment = 0
        self.addresses_read = []

    def __call__(self, address):
        with self.lock:
            self.reading_now += 1
            self.most_read_at_one_moment = max(self.most_read_at_one_moment, self.reading_now)
            self.addresses_read.append(address)
        time.sleep(SECONDS_EACH_SOURCE_TAKES)
        with self.lock:
            self.reading_now -= 1
        source_number = address.rsplit("/", 1)[-1]
        return SourceReading("read", 200, address, f"Finding number {source_number} was measured carefully across the whole survey period.")


@given('a draft that cites twelve sources, each of which takes a moment to answer')
def draft_with_twelve_slow_sources(context):
    context.entries = {f"source{number}": {"id": f"source{number}", "title": f"Source {number}", "URL": f"https://example.org/source/{number}"}
                       for number in range(1, SOURCE_COUNT + 1)}
    context.body = "\n\n".join(f"Finding number {number} was measured carefully [@source{number}]." for number in range(1, SOURCE_COUNT + 1))
    context.slow_sources = SlowSourcesThatCountOverlap()


@when('the citation check is run on answers that confirm every source')
def run_check(context):
    answers = {
        "textDigest": checked_text_digest(context.body, context.entries),
        "sources": {key: {"exists": "confirmed", "sourceKind": "original paper", "primary": True} for key in context.entries},
        "passages": [],
    }
    context.outcome = verify_citation_check(answers, version_id="draft-v1", version_number=1, body=context.body, entries=context.entries,
                                            read_source=context.slow_sources, checked_by="checker", checked_at="2026-12-13T17:00:00Z")


@then('more than one source was being read at the same moment')
def read_at_the_same_time(context):
    assert context.slow_sources.most_read_at_one_moment > 1, context.slow_sources.most_read_at_one_moment


@then('every source was read exactly once')
def read_once_each(context):
    assert sorted(context.slow_sources.addresses_read) == sorted(entry["URL"] for entry in context.entries.values()), context.slow_sources.addresses_read


@then("the check is judged on what each source said")
def judged_on_readings(context):
    readable_findings = [finding for finding in context.outcome.findings if finding.get("check") in ("readable", "exists")]
    assert readable_findings == [], readable_findings
