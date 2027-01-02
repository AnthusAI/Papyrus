from __future__ import annotations

import contextlib
import io
import json
import unittest

from papyrus_content.edge_invalidation import (
    MAXIMUM_ATTEMPTS,
    WholeSiteInvalidationRefused,
    collapse_under_prefixes,
    invalidate_distribution,
)


class FakeThrottle(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.response = {"Error": {"Code": code}}


class RecordingCloudFront:
    def __init__(self, failures: list[Exception] | None = None) -> None:
        self.calls: list[dict] = []
        self._failures = list(failures or [])

    def create_invalidation(self, **arguments) -> None:
        if self._failures:
            raise self._failures.pop(0)
        self.calls.append(arguments)


def run(paths, client, sleeps=None):
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        result = invalidate_distribution("EDIST", paths, client, sleep=(sleeps.append if sleeps is not None else lambda _s: None))
    return result, output.getvalue()


class EdgeInvalidationTests(unittest.TestCase):
    def test_paths_are_deduplicated_and_counted(self) -> None:
        client = RecordingCloudFront()
        result, output = run(["/p/1.html", "/p/2.html", "/p/1.html"], client)
        self.assertEqual(result, ["/p/1.html", "/p/2.html"])
        self.assertEqual([call["InvalidationBatch"]["Paths"]["Quantity"] for call in client.calls], [2])
        self.assertEqual([json.loads(line)["InvalidatedPaths"] for line in output.splitlines()], [2])

    def test_many_paths_are_one_counted_wildcard(self) -> None:
        client = RecordingCloudFront()
        result, output = run([f"/p/{number}.html" for number in range(600)], client)
        self.assertEqual(result, ["/*"])
        self.assertEqual(len(client.calls), 1)
        self.assertEqual([json.loads(line)["InvalidatedPaths"] for line in output.splitlines()], [1])

    def test_non_ascii_paths_are_percent_encoded(self) -> None:
        client = RecordingCloudFront()
        result, _ = run(["/articles/café/"], client)
        self.assertEqual(result, ["/articles/caf%C3%A9/"])

    def test_a_wildcard_is_refused(self) -> None:
        with self.assertRaises(WholeSiteInvalidationRefused):
            run(["/*"], RecordingCloudFront())

    def test_throttling_is_retried_with_growing_delays(self) -> None:
        client = RecordingCloudFront([FakeThrottle("Throttling"), FakeThrottle("TooManyInvalidationsInProgress")])
        sleeps: list[float] = []
        run(["/a"], client, sleeps)
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(sleeps, [1.0, 2.0])

    def test_persistent_throttling_raises_after_the_attempt_limit(self) -> None:
        client = RecordingCloudFront([FakeThrottle("Throttling")] * MAXIMUM_ATTEMPTS)
        with self.assertRaises(FakeThrottle):
            run(["/a"], client)

    def test_other_errors_are_not_retried(self) -> None:
        client = RecordingCloudFront([FakeThrottle("AccessDenied")])
        sleeps: list[float] = []
        with self.assertRaises(FakeThrottle):
            run(["/a"], client, sleeps)
        self.assertEqual(sleeps, [])

    def test_no_paths_makes_no_call(self) -> None:
        client = RecordingCloudFront()
        self.assertEqual(run([], client)[0], [])
        self.assertEqual(client.calls, [])


class PrefixWildcardTests(unittest.TestCase):
    """PPY-a5b91c: a publish's paths collapse under their prefixes, which CloudFront bills as one path each."""

    PUBLISH = [  # a Machines on Machines publish of 2026-12-09: 18 exact paths
        "/agents/articles/index.html", "/articles/explainable-journalism/index.md", "/es/", "/zh/", "/index.md",
        "/articles/explainable-journalism/index.html", "/articles/index.html", "/agents/articles/index.md", "/articles/index.md", "/",
        "/articles/explainable-journalism/", "/zh/index.md", "/articles/", "/zh/index.html", "/agents/articles/", "/index.html", "/es/index.html", "/es/index.md",
    ]

    def test_a_real_publish_of_eighteen_paths_becomes_seven(self) -> None:
        listed, skipped = collapse_under_prefixes(self.PUBLISH, 25)
        self.assertEqual(listed, ["/agents/articles/*", "/articles/*", "/es/*", "/zh/*", "/index.md", "/", "/index.html"])
        self.assertEqual(skipped, [])

    def test_every_path_is_covered(self) -> None:
        for cap in (1, 3, 7, 25):
            listed, skipped = collapse_under_prefixes(self.PUBLISH, cap)
            purged = listed + skipped
            for path in self.PUBLISH:
                self.assertTrue(any(path == entry or (entry.endswith("*") and path.startswith(entry[:-1])) for entry in purged), (cap, path))

    def test_a_lone_path_stays_exact(self) -> None:
        self.assertEqual(collapse_under_prefixes(["/articles/a/index.html", "/videos/b/"], 25), (["/articles/a/index.html", "/videos/b/"], []))

    def test_over_the_cap_the_deepest_paths_widen_first(self) -> None:
        self.assertEqual(collapse_under_prefixes(["/a/b/c/x.html", "/a/b/y.html", "/top.txt"], 2), (["/a/b/*", "/top.txt"], []))

    def test_the_whole_site_is_never_produced(self) -> None:
        listed, skipped = collapse_under_prefixes(["/", "/index.html", "/index.md", "/robots.txt", "/a/x/", "/b/x/"], 2)
        self.assertNotIn("/*", listed + skipped)
        self.assertEqual(len(listed), 2)
        self.assertEqual(listed + skipped, ["/", "/index.html", "/index.md", "/robots.txt", "/a/*", "/b/*"])

    def test_a_caller_wildcard_is_refused(self) -> None:
        with self.assertRaises(WholeSiteInvalidationRefused):
            collapse_under_prefixes(["/articles/*"], 25)


if __name__ == "__main__":
    unittest.main()
