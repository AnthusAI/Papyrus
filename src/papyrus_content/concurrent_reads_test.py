import threading
import time

import pytest

from papyrus_content.concurrent_reads import EditorialStoreAnsweringOnce, read_side_by_side


def test_answers_come_back_in_the_order_the_reads_were_given_whichever_finishes_first():
    reads = [lambda: (time.sleep(0.05), "slow")[1], lambda: "fast"]
    assert read_side_by_side(reads) == ["slow", "fast"]


def test_reads_wait_for_each_other_only_as_long_as_the_slowest():
    started = time.monotonic()
    read_side_by_side([lambda: time.sleep(0.2)] * 8)
    assert time.monotonic() - started < 0.6


def test_no_more_reads_run_at_once_than_the_limit_allows():
    running, most_running, guard = 0, 0, threading.Lock()

    def read():
        nonlocal running, most_running
        with guard:
            running += 1
            most_running = max(most_running, running)
        time.sleep(0.02)
        with guard:
            running -= 1

    read_side_by_side([read] * 20, most_at_once=3)
    assert most_running <= 3


def test_a_failed_read_fails_the_whole_group_with_its_own_error():
    def broken():
        raise RuntimeError("the site refused")

    with pytest.raises(RuntimeError, match="the site refused"):
        read_side_by_side([lambda: 1, broken, lambda: 3])


class CountingStore:
    context_mode = "cloud"

    def __init__(self):
        self.calls = []

    def list_policies(self):
        self.calls.append("list_policies")
        time.sleep(0.05)
        return [{"id": "policy"}]

    def get_editorial_context(self, section):
        self.calls.append(("context", section))
        return {"section": section}

    def publication_key(self):
        self.calls.append("publication_key")
        return "publication"


def test_two_packs_asking_at_the_same_moment_make_each_read_once_and_each_get_their_own_copy():
    store = CountingStore()
    shared = EditorialStoreAnsweringOnce(store)
    first, second = read_side_by_side([shared.list_policies, shared.list_policies])
    assert store.calls == ["list_policies"]
    first.append("changed")
    assert second == [{"id": "policy"}]
    shared.get_editorial_context("news"), shared.get_editorial_context("news"), shared.get_editorial_context("opinion")
    assert store.calls[1:] == [("context", "news"), ("context", "opinion")]
    assert shared.context_mode == "cloud"
