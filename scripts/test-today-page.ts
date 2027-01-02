import assert from "node:assert/strict";
import * as React from "react";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { FIXTURE_TODAY } from "../lib/today-fixture";
import { failedInLast24Hours, failureGroupLine, failureReasonWords } from "../lib/failure-groups";
import { OTHER_WORDS, OUTCOME_WORDS, automationsHref, overdueWakeRefusedText, stopRefusedText, withoutGoingOut, overdueWakeSentText, costText, countWords, dayTitle, dollars, reasonsText, reviewRequestHref, withoutAttentionRun, type TodayResult } from "../lib/today-overview";

function text(html: string): string {
  return html.replace(/<[^>]+>/g, " ").replace(/&amp;/g, "&").replace(/&#x27;/g, "'").replace(/\s+/g, " ");
}

async function main() {
  (globalThis as { React?: typeof React }).React = React;
  const { TodayView } = await import("../components/today-view");
  const render = (result: TodayResult | null) => renderToStaticMarkup(createElement(TodayView, { result }));

  // A day with runs shows counts per responsibility and outcome, each as its words and its count.
  const html = render(FIXTURE_TODAY);
  const page = text(html);
  for (const expected of [
    "Today", "Monday 16 November 2026 · America/New_York", "15 runs · $0.43 (cost unknown for 1 run)",
    "Rate and curate", "Did it 6", "Nothing to do 1", "Asked 1", "Translate", "Did it 2", "Failed 1", "Outcome unknown 1", "Announce", "Nothing to do 3",
  ]) assert.ok(page.includes(expected), `page shows: ${expected}`);

  // A run that decided there was nothing to do shows its reason, without opening anything.
  assert.match(html, /data-today-reason="nothing"/);
  assert.ok(page.includes("Nothing to do: 2 not_rated, 1 under_channel_bar"), "the nothing-to-do reasons are on the line");
  assert.ok(page.includes("Failed: 1 timed_out") && page.includes("Asked: 1 needs_review"), "failed and asked reasons are on the line");

  // An agent that did not run says so and why.
  for (const expected of ["Did not run", "Weekly digest", "Disabled: the router starts nothing for a disabled automation", "Daily summary", "Nothing woke it today"])
    assert.ok(page.includes(expected), `did-not-run shows: ${expected}`);
  assert.match(html, /data-today-did-not-run="digest.weekly"[^>]*data-today-why="disabled"/);

  // One line per send: the lists, the items, the counts in words, the cost and where it stands, with a mark and its words.
  for (const expected of ["Sends", "weekly", "5 items", "no cost recorded", "Sent", "Sent 12", "Suppressed 1", "Skipped 2", "Delivered 11", "Bounced 1"])
    assert.ok(page.includes(expected), `a send shows: ${expected}`);
  assert.ok(!page.includes("Complained 0") && !page.includes("Queued 0"), "a count of zero is left out");
  assert.match(html, /data-today-send="announcement-weekly#email#site#g1"[^>]*data-today-send-state="sent"/);
  const status = /<p[^>]*data-today-send-status[^>]*>(.*?)<\/p>/.exec(html)?.[1] ?? "";
  assert.match(status, /<svg[^>]*aria-hidden="true"/, "a send's state has a mark");
  assert.ok(text(status).includes("Sent"), "and its words");
  assert.ok(!render({ ...FIXTURE_TODAY, sends: [] }).includes("data-today-sends"), "a day with no sends has no Sends section");
  // What only a person can move comes first: Waiting for you, then Needs attention, then Due today, then what ran.
  const order = ["data-today-waiting", "data-today-attention", "data-today-due-list", "data-today-rows"].map((marker) => html.indexOf(marker));
  assert.ok(order.every((position) => position >= 0), "every section is on the page");
  assert.deepEqual(order, [...order].sort((a, b) => a - b), "what needs a person comes first, then what is due, then what ran");
  for (const expected of ["Waiting for you (3)", "Needs attention (3)", "Due today (5)"]) assert.ok(page.includes(expected), `a heading says: ${expected}`);

  // A hard gate, the announcement draft's soft review and the day's rating review wait for a person, each with its Answer action into the Notification Center.
  for (const id of ["gate-run-announce-7", "announce-draft-x-1", "rr-ratings-2026-11-16"]) {
    const card = new RegExp(`<li[^>]*data-today-review="${id}"[^>]*>([\\s\\S]*?)</li>`).exec(html)?.[1] ?? "";
    assert.ok(card, `${id} is waiting for you`);
    assert.match(card, /<svg[^>]*aria-hidden="true"/, `${id} has a mark`);
    assert.match(card, new RegExp(`href="${reviewRequestHref(id).replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}"[^>]*>[\\s\\S]*?Answer`), `${id} opens in the Notification Center to be answered`);
  }
  assert.equal(reviewRequestHref("rr-ratings-2026-11-16"), "/newsroom/needs-me/rr-ratings-2026-11-16");
  assert.ok(page.includes("Hard gate: nothing proceeds without an answer") && page.includes("goes on without review at 3:30 PM"), "a review says what kind it is and when it goes on");

  // A Delivery that goes on its own unless a person stops it is listed under Going out unless you stop it, between Waiting for you and Needs attention, with its one action.
  const sections = ["data-today-waiting", "data-today-going-out-list", "data-today-attention"].map((marker) => html.indexOf(marker));
  assert.ok(sections.every((position) => position >= 0) && sections[0] < sections[1] && sections[1] < sections[2], "Going out unless you stop it sits between Waiting for you and Needs attention");
  assert.ok(page.includes("Going out unless you stop it (1)"), "its heading counts it");
  const goingCard = /<li[^>]*data-today-going-out="announcement-soft-1#x#machines#g1"[^>]*>([\s\S]*?)<\/li>/.exec(html)?.[1] ?? "";
  assert.ok(text(goingCard).includes("X post for Explainable Journalism goes at 12:01 PM unless you stop it"), "the line says what goes, when, and that a person can stop it");
  assert.match(goingCard, /<svg[^>]*aria-hidden="true"/, "it has a mark");
  assert.match(goingCard, /data-today-action="stop"[^>]*data-today-action-delivery="announcement-soft-1#x#machines#g1"/, "it has the one action, Stop, naming the Delivery");
  assert.match(goingCard, /href="\/newsroom\/announcements\/announcement-soft-1%23x%23machines%23g1"/, "it opens the Delivery's own page");
  const stopButton = (markup: string) => /<button[^>]*data-today-action="stop"[^>]*>/.exec(markup)?.[0] ?? "";
  assert.ok(/disabled=""/.test(stopButton(html)), "with no way to stop it the button is disabled");
  const stoppable = renderToStaticMarkup(createElement(TodayView, { result: FIXTURE_TODAY, onStop: async () => ({ state: "stopped" as const, words: "Stopped." }) }));
  assert.ok(stopButton(stoppable) && !/disabled=""/.test(stopButton(stoppable)), "Stop is enabled on Today");
  const { StopAction } = await import("../components/today-view");
  const goingEntry = FIXTURE_TODAY.goingOut![0];
  for (const outcome of [{ state: "stopped" as const, words: "Stopped. It will not go out." }, { state: "refused" as const, words: stopRefusedText("not_authorized") }]) {
    const shown = renderToStaticMarkup(createElement(StopAction, { entry: goingEntry, onStop: async () => outcome, initialOutcome: outcome }));
    const line = new RegExp(`<span[^>]*data-today-stop-outcome="${outcome.state}"[^>]*>([\\s\\S]*?)</span>`).exec(shown)?.[1] ?? "";
    assert.match(line, /^<svg[^>]*aria-hidden="true"/, `${outcome.state} has a Lucide mark`);
    assert.ok(text(line).includes(outcome.words), `${outcome.state} says what happened in words`);
  }
  assert.equal(stopRefusedText("not_authorized"), "Only editors and admins stop an announcement. Nothing was stopped.");
  assert.ok(!render(withoutGoingOut(FIXTURE_TODAY, goingEntry.id)).includes("data-today-going-out-list"), "a stopped Delivery leaves the list");
  assert.ok(text(render({ ...FIXTURE_TODAY, goingOut: [] })).includes("Nothing is going out on its own."), "a day with none says so");
  assert.ok(text(render({ ...FIXTURE_TODAY, goingOut: undefined })).includes("Nothing is going out on its own."), "an answer from a site that does not send the list says so");

  // An unknown run shows with Settle, a failure with Acknowledge, an overdue Delivery as Overdue with its local due time and Wake now.
  assert.match(html, /data-today-attention-run="run-t3"[^>]*data-today-attention-outcome="unknown"[\s\S]*?data-today-action="settle"[^>]*data-today-action-run="run-t3"/);
  assert.match(html, /data-today-attention-run="run-t2"[^>]*data-today-attention-outcome="failed"[\s\S]*?data-today-action="acknowledge"[^>]*data-today-action-run="run-t2"/);
  assert.ok(page.includes("Outcome unknown (interrupted)") && page.includes("Settle") && page.includes("Acknowledge"), "the runs say what came of them and their action");
  assert.ok(html.includes('data-today-overdue="announcement-daily#email#site#g1"') && page.includes("was due 6:00 AM (release) and nothing ran") && page.includes("Wake now"), "an overdue record is listed, in local time");
  // Wake now on an Overdue record is enabled when the page can send it, and says what happened in words beside a Lucide mark (an svg, not a text glyph).
  const { WakeOverdueAction } = await import("../components/today-view");
  const overdueEntry = FIXTURE_TODAY.attention.find((entry) => entry.kind === "overdue");
  assert.ok(overdueEntry && overdueEntry.kind === "overdue" && overdueEntry.action.available === true, "the fixture's Overdue Delivery offers Wake now");
  const wakeButton = (markup: string) => /<button[^>]*data-today-action="wake_now"[^>]*>/.exec(markup)?.[0] ?? "";
  assert.ok(wakeButton(html) && /disabled=""/.test(wakeButton(html)), "with no way to send it the button is disabled");
  const wakeable = renderToStaticMarkup(createElement(TodayView, { result: FIXTURE_TODAY, onWakeOverdue: async () => ({ state: "sent" as const, words: "sent" }) }));
  assert.ok(wakeButton(wakeable) && !/disabled=""/.test(wakeButton(wakeable)), "Wake now is enabled on Today");
  assert.match(wakeButton(wakeable), /data-today-action-record="Delivery"[^>]*/, "it names the record it wakes");
  assert.ok(wakeable.includes("data-today-wake-reason"), "it asks why");
  for (const outcome of [{ state: "sent" as const, words: overdueWakeSentText({ record: "Delivery", id: "d1", dueAt: "2026-11-16T11:00:00Z", waitingFor: "release", wakeKey: "deliver|d1|2026-11-16T11:00:00Z|due", requestedBy: "ada@example.test", reason: "r", shown: "" }) },
                         { state: "refused" as const, words: overdueWakeRefusedText("constraint_conflict", "Delivery d1 is not Overdue. Nothing was sent.") }]) {
    const shown = renderToStaticMarkup(createElement(WakeOverdueAction, { entry: overdueEntry as never, onWakeOverdue: async () => outcome, initialOutcome: outcome }));
    const line = new RegExp(`<span[^>]*data-today-wake-outcome="${outcome.state}"[^>]*>([\\s\\S]*?)</span>`).exec(shown)?.[1] ?? "";
    assert.match(line, /^<svg[^>]*aria-hidden="true"/, `${outcome.state} has a Lucide mark`);
    assert.ok(text(line).includes(outcome.words), `${outcome.state} says what happened in words`);
  }
  assert.ok(overdueWakeSentText({ record: "Delivery", id: "d1", dueAt: "", waitingFor: null, wakeKey: "", requestedBy: "ada@example.test", reason: "", shown: "" }).includes("with the same key"));
  assert.equal(overdueWakeRefusedText("not_authorized"), "Only editors and admins wake a record now. Nothing was sent.");
  assert.ok(!render({ ...FIXTURE_TODAY, attention: [] }).includes('data-today-attention"'), "a day with nothing to attend to says so");
  assert.ok(text(render({ ...FIXTURE_TODAY, attention: [] })).includes("Nothing needs attention."));
  assert.ok(text(render({ ...FIXTURE_TODAY, waiting: [] })).includes("Nothing is waiting for you."));

  // Acknowledging takes the run off the list.
  const acknowledged = withoutAttentionRun(FIXTURE_TODAY, "run-t2");
  assert.ok(!render(acknowledged).includes('data-today-attention-run="run-t2"') && render(acknowledged).includes('data-today-attention-run="run-t3"'), "only the acknowledged run leaves");

  // Due times are in the site's time zone, each with its mark and words.
  for (const expected of ["6:00 AM Scheduled wake Daily summary", "2:00 PM Publishes Eternal October", "3:30 PM Locks x machines not yet approved", "4:00 PM Goes out x machines"])
    assert.ok(page.includes(expected), `due today shows: ${expected}`);
  const dues = [...html.matchAll(/<li[^>]*data-today-due="[^"]*"[^>]*>(.*?)<\/li>/g)];
  assert.equal(dues.length, 5);
  for (const [, inner] of dues) assert.match(inner, /<svg[^>]*aria-hidden="true"/, "each due time has a mark");
  assert.ok(text(render({ ...FIXTURE_TODAY, timeZone: "UTC", timeZoneSource: "none", timeZoneNote: "This site names no time zone (publication.timeZone), so times are in UTC." })).includes("names no time zone"), "a site with no zone says so");

  // Cost is the sum of the runs; a run with no recorded cost is counted as unknown, not free.
  assert.ok(page.includes("3 runs · $0.00"), "the announce line costs nothing, and says so");
  assert.ok(page.includes("4 runs · $0.41 (cost unknown for 1 run)"), "the translate line says one run has no cost");
  assert.equal(costText({ costUsd: 0.41, costKnownRuns: 3, costUnknownRuns: 1 }), "$0.41 (cost unknown for 1 run)");
  assert.equal(costText({ costUsd: 0, costKnownRuns: 0, costUnknownRuns: 2 }), "cost unknown for 2 runs");
  assert.equal(costText({ costUsd: 0, costKnownRuns: 0, costUnknownRuns: 0 }), "no runs");
  assert.equal(dollars(0), "$0.00");
  assert.equal(dollars(0.0025), "$0.0025");

  // Each line opens the runs: the runs are listed under it, and it links to the Automation page for its automation.
  assert.match(html, /data-today-run="run-t2"[^>]*data-today-run-outcome="failed"/);
  assert.ok(page.includes("Failed (timed_out)") && page.includes("Error: timed out after 840 s"), "a run lists its outcome words and error");
  assert.match(html, /href="\/newsroom\/administration\/automations\?automation=rate\.new-references"/, "a line links to its runs");
  assert.equal(automationsHref("a b"), "/newsroom/administration/automations?automation=a%20b");

  // Status is a mark and its words, never colour alone: every count and every run has an icon and the words, and no colour is in the markup.
  const counts = [...html.matchAll(/<li[^>]*data-today-count="([a-zA-Z]+)"[^>]*>(.*?)<\/li>/g)];
  assert.ok(counts.length === 7, "every count is listed");
  for (const [, key, inner] of counts) {
    assert.match(inner, /<svg[^>]*aria-hidden="true"/, `${key} has a mark`);
    assert.ok(text(inner).includes(countWords(key as never)), `${key} has its words`);
  }
  assert.ok(!/style=|color|border/.test(html.replace(/text-muted-foreground/g, "")), "no inline colour and no border classes");
  assert.equal(OUTCOME_WORDS.unknown, "Outcome unknown");
  assert.equal(OTHER_WORDS.beforeOutcomes, "Recorded before outcomes");

  // A run still going, and a run recorded before outcomes, are counted in words with a mark.
  const going = { ...FIXTURE_TODAY, rows: [{ ...FIXTURE_TODAY.rows[0], counts: { ...FIXTURE_TODAY.rows[0].counts, notFinished: 1, beforeOutcomes: 1 } }] };
  const goingText = text(render(going));
  assert.ok(goingText.includes("Not finished yet 1") && goingText.includes("Recorded before outcomes 1"));

  // A quiet day says so; the other states say so plainly; a refused request shows no data.
  assert.ok(text(render({ ...FIXTURE_TODAY, rows: [], didNotRun: [], totals: { ...FIXTURE_TODAY.totals, runs: 0, costKnownRuns: 0, costUnknownRuns: 0, costUsd: 0 } })).includes("Nothing ran in this day."));
  assert.ok(text(render(null)).includes("Loading what ran today"));
  assert.ok(text(render({ state: "unavailable" })).includes("could not be read right now"));
  assert.ok(text(render({ error: "forbidden" })).includes("Today is for editors and admins"));
  assert.ok(!render({ error: "forbidden" }).includes("What ran"), "a refused request shows no data");


  // Failing: one line for each agent and reason with its count and latest time, newest first; each opens to its runs; the reason is in plain words with its code beside it;
  // a group that failed in the last 24 hours is marked, an older one is not.
  const groups = [...html.matchAll(/data-today-failure-group="([^"]+)"[^>]*?data-today-failure-recent="(true|false)"/g)];
  assert.deepEqual(groups.map((group) => group[1]), ["run-announce-x-9", "run-announce-2", "run-translate-old-1"], "groups are newest first");
  assert.deepEqual(groups.map((group) => group[2]), ["true", "false", "false"], "only the group from the last 24 hours is marked recent");
  assert.equal([...html.matchAll(/data-today-failure-recent-label/g)].length, 1, "one group carries the label");
  for (const expected of [
    "Announce on X · 1 run · latest Monday 16 November, 10:30 AM", "Announce · 3 runs · latest Sunday 15 November, 9:00 AM", "Translate · 2 runs · latest Friday 13 November, 9:00 AM",
    "The site's write door refused the write: the run was not the one responsible for it ( door_responsibility_mismatch )", "The procedure stopped with an error ( procedure_error )",
    "The run took too long and was stopped ( timed_out )", "Last 24 hours",
  ]) assert.ok(page.includes(expected), `Failing shows: ${expected}`);
  assert.ok(/<details>/.test(html) && !/<details open/.test(html), "a group is closed until opened");
  assert.equal([...html.matchAll(/data-today-failure-run="/g)].length, 6, "opening a group lists each of its runs");
  assert.equal(failureReasonWords(null), "No reason was recorded");
  assert.equal(failureReasonWords("door_something_new"), "The site's write door refused a write: something new");
  assert.equal(failureReasonWords("no_new_filing"), "No new filing");
  assert.equal(failedInLast24Hours({ lastAt: "2026-11-15T17:00:00Z" }, "2026-11-16T17:00:00Z"), true, "exactly 24 hours is still recent");
  assert.equal(failedInLast24Hours({ lastAt: "2026-11-15T16:59:59Z" }, "2026-11-16T17:00:00Z"), false);
  assert.equal(failedInLast24Hours({ lastAt: null }, "2026-11-16T17:00:00Z"), false);
  assert.equal(failureGroupLine({ title: "Announce", count: 1, lastLocal: null, lastAt: null }), "Announce · 1 run · latest time unknown");

  // Wording helpers.
  assert.equal(reasonsText({ under_channel_bar: 1, not_rated: 2 }), "2 not_rated, 1 under_channel_bar");
  assert.equal(dayTitle("2026-11-16"), "Monday 16 November 2026");
  assert.equal(dayTitle("not a day"), "not a day");

  // The word the product avoids does not appear in anything the page says.
  assert.ok(!/\bdesk\b/i.test(page), "no avoided vocabulary");

  console.log("today page: ok");
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
