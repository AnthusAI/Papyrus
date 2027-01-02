import type { DoorAnswer, IssueDoor, IssueEntry, IssueView, LeftOut } from "./issue-story";

/**
 * A demo issue for `?demo=1` and the LAN preview: a weekly issue in memory, with the rules the backend applies (`announcements/issue_story.py`, `assembly.py`): a removal needs a reason,
 * a person's rewrite pins the entry, an edit after approval returns the issue to draft, an issue with no entries cannot be approved, and a removed Story is never added back.
 * Nothing is sent or stored. `arrive` and `rateDown` stand for the inserter's wakes so the preview can show them.
 */
const entry = (story: string, title: string, blurb: string, stars: number, why: string): IssueEntry => ({ story, title, blurb, owner: "machine", pinned: false, stars, addedBy: "assembler", addedAt: "Tue 09:12", why });

export function createDemoIssueDoor() {
  let version = 6;
  let status: IssueView["status"] = "draft";
  let note: string | undefined;
  let entries: IssueEntry[] = [
    entry("tide-tables", "Tide tables, redrawn", "The new tables are out, and the old ones were wrong by an hour.", 5, "Reached five stars Tue 09:12"),
    entry("slow-water", "Slow water", "A year of measurements from one estuary.", 4, "Reached four stars Tue 14:40"),
    entry("deep-time", "Deep time in the archive", "How a repository outlives its authors.", 3, "Reached three stars Wed 08:05"),
  ];
  let leftOut: LeftOut[] = [
    { story: "tides-again", title: "Tides, again", kind: "duplicate", reason: "A duplicate of Tide tables, redrawn: the same source" },
    { story: "old-maps", title: "Old maps, new data", kind: "below_floor", reason: "Rated two stars; the floor is three" },
    { story: "quiet-engine", title: "The quiet engine", kind: "already_sent", reason: "In last week's issue" },
  ];
  const view = (): IssueView => ({ title: "Weekly: 2026-W48", version, status, approvedBy: status === "approved" ? "ryan" : undefined, sendsAt: "Mon 04:00, New York", entries: entries.map((e) => ({ ...e })), leftOut: leftOut.map((l) => ({ ...l })), note });
  const ok = (): DoorAnswer => ({ ok: true, view: view() });
  const bump = (what: string) => {
    version += 1;
    if (status === "approved") { status = "draft"; note = `Edited after approval (${what}): approve again. The inserter has resumed.`; }
    else note = undefined;
  };
  const door: IssueDoor = {
    read: async () => ok(),
    remove: async (story, reason) => {
      if (!reason.trim()) return { ok: false, message: "A reason is needed to remove a Story from the issue: say why in one line." };
      const found = entries.find((e) => e.story === story);
      if (!found) return { ok: false, message: `${story} is not in this issue.` };
      entries = entries.filter((e) => e.story !== story);
      leftOut = [{ story, title: found.title, kind: "excluded", reason: reason.trim(), by: "ada", at: "just now" }, ...leftOut];
      bump(`removed ${found.title}`);
      return ok();
    },
    restore: async (story) => {
      const found = leftOut.find((l) => l.story === story && l.kind === "excluded");
      if (!found) return { ok: false, message: "Only a Story a person removed can be restored." };
      leftOut = leftOut.filter((l) => l !== found);
      entries = [...entries, { ...entry(story, found.title, "Restored by a person.", 4, "Restored by ada"), owner: "human", pinned: true, addedBy: "ada", addedAt: "just now" }];
      bump(`restored ${found.title}`);
      return ok();
    },
    rewrite: async (story, blurb) => {
      const found = entries.find((e) => e.story === story);
      if (!found) return { ok: false, message: `${story} is not in this issue.` };
      entries = entries.map((e) => (e.story === story ? { ...e, blurb, owner: "human", pinned: true, why: "Rewritten by ada: pinned, the inserter never changes it" } : e));
      bump(`rewrote ${found.title}`);
      return ok();
    },
    approve: async () => {
      if (!entries.length) return { ok: false, message: "An issue with no entries cannot be approved: nothing qualified yet." };
      status = "approved";
      note = undefined;
      return ok();
    },
  };
  return {
    door,
    /** The inserter adds a Story that reached the floor (it does nothing while the issue is approved). */
    arrive: () => {
      if (status === "approved") return view();
      if (!entries.some((e) => e.story === "new-charts") && !leftOut.some((l) => l.story === "new-charts")) { entries = [...entries, entry("new-charts", "New charts for old coasts", "Charts redrawn from a decade of surveys.", 4, "Reached four stars just now")]; version += 1; }
      return view();
    },
    /** A Story already in the issue is rated under the floor: it leaves, even when pinned, and an approved issue returns to draft. */
    rateDown: () => {
      const found = entries[entries.length - 1];
      if (!found) return view();
      entries = entries.filter((e) => e !== found);
      leftOut = [{ story: found.story, title: found.title, kind: "below_floor", reason: "Rated down to two stars; the floor is three" }, ...leftOut];
      bump(`${found.title} fell under the floor`);
      return view();
    },
  };
}
