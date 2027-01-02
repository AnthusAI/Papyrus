"""The item-pages pass in parts: on a large site rendering every item page takes longer than a function may run, so the pass stops when it is out
of time, names where it stopped, and the next part goes on from there. Together the parts write what one pass writes."""

from __future__ import annotations

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from papyrus_content.projection.engine import project_all, project_item_pages  # noqa: E402
from procedures.newsroom.tests.incremental_site import Site, add_item, tree_digests  # noqa: E402

ITEMS = 6


def quiet(function, *args, **kwargs):
    with contextlib.redirect_stdout(io.StringIO()):
        return function(*args, **kwargs)


class ItemPagesInPartsTest(unittest.TestCase):
    def make_site(self, name: str) -> Site:
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        site = Site("feed", Path(work.name) / name)
        for number in range(ITEMS):
            add_item(site, f"item-{number}", f"seed-{number}", date=f"2026-01-{number + 1:02d}")
        quiet(project_all, site.context)
        for item_id in list(site.drafts):   # every item page now differs from what the store holds
            site.drafts[item_id].body = f"Changed {item_id}.\n"
            site.publish(item_id)
        return site

    def test_a_pass_with_time_to_spare_reaches_the_end(self) -> None:
        site = self.make_site("whole")
        report = quiet(project_item_pages, site.context, out_of_time=lambda: False)
        self.assertIsNone(report.resume_after)
        self.assertTrue(report.written)

    def test_out_of_time_it_stops_names_the_last_item_and_the_parts_write_what_one_pass_writes(self) -> None:
        whole = self.make_site("whole")
        quiet(project_item_pages, whole.context)

        parts = self.make_site("parts")
        budget = iter([False, False, True])   # time for two more items after the first, then out of time
        first = quiet(project_item_pages, parts.context, out_of_time=lambda: next(budget, True))
        self.assertEqual(first.resume_after, "item-2")   # items go in id order: item-0, item-1, item-2, then it stopped
        rest = []
        cursor = first.resume_after
        while cursor is not None:
            report = quiet(project_item_pages, parts.context, after=cursor, out_of_time=lambda: True)
            rest.append(report)
            self.assertNotEqual(report.resume_after, cursor, "every part renders at least one item, so the pass always moves on")
            cursor = report.resume_after
        self.assertEqual(len(rest), ITEMS - 3)   # one item per part when every check says out of time
        self.assertEqual(tree_digests(parts.work / "incremental"), tree_digests(whole.work / "incremental"))

    def test_a_part_that_starts_after_the_last_item_has_nothing_left(self) -> None:
        site = self.make_site("tail")
        report = quiet(project_item_pages, site.context, after=f"item-{ITEMS - 1}", out_of_time=lambda: True)
        self.assertIsNone(report.resume_after)
        self.assertEqual(report.written, [])


if __name__ == "__main__":
    unittest.main()
