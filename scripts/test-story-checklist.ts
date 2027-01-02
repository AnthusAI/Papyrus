import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import {
  checklistProgressLabel,
  dismissReasonProblem,
  openFlagsSentence,
  checklistProgressText,
  formatStepTime,
  projectStoryStepIssues,
  skipVersionText,
  stepActorText,
  stepChangeProblem,
  noteProblem,
  storyStepNotes,
  storyClaims,
  claimsProgressText,
  VISIBLE_STEP_NOTES,
  storyChecklistSummary,
  storyStepsFromItems,
  summarizeStoryChecklist,
  type StoryStepRecord,
} from "../lib/story-checklist";
import { projectContentItemBoard } from "../lib/newsroom-board";
import { PREVIEW_CHECKLIST_TEMPLATE, PREVIEW_CHECKLIST_TEMPLATE_VERSION, addLocalPreviewStoryStepNote, createLocalPreviewContentItemVersions, createLocalPreviewStoryChecklist, resetLocalPreviewStoryChecklists, setLocalPreviewStoryStep } from "../lib/local-preview-seed";
import { SYSTEM_ITEM_TYPES, isStoryItemType, storyItemTypeFilter } from "../lib/content-item-lifecycle";

const summary = { templateVersion: 2, total: 9, open: 3, done: 3, skipped: 2, not_applicable: 1, requiredOpen: ["draft"] };

function step(key: string, order: number, state: StoryStepRecord["state"], extra: Partial<StoryStepRecord> = {}): StoryStepRecord {
  return { id: `step-s1-${key}`, storyLineageId: "s1", stepKey: key, stepOrder: order, templateVersion: 2, state, notes: [], ...extra };
}

test("the card line is done and not-applicable steps over all steps, then the skipped count", () => {
  assert.equal(checklistProgressText(summary), "4/9 · 2 skipped");
  assert.equal(checklistProgressText({ ...summary, skipped: 0, not_applicable: 0 }), "3/9");
  assert.match(checklistProgressLabel(summary), /^Checklist: 4\/9 · 2 skipped \(3 done, 1 not applicable, 2 skipped, 3 open\)$/);
});

test("the summary is read from a version's metadata, as an object or as the JSON text the backend stores", () => {
  assert.deepEqual(storyChecklistSummary({ checklist: summary }), summary);
  assert.deepEqual(storyChecklistSummary(JSON.stringify({ frontMatterYaml: "x", checklist: summary })), summary);
  assert.equal(storyChecklistSummary(null), null);
  assert.equal(storyChecklistSummary("not json"), null);
  assert.equal(storyChecklistSummary({ checklist: { total: 0 } }), null, "a Story with no steps has no summary");
  assert.deepEqual(storyChecklistSummary({ checklist: { total: 2, done: 1, open: 1 } })?.requiredOpen, [], "missing fields read as zero or empty");
});

test("summarizing steps counts each state and lists the required steps still open", () => {
  const steps = [step("choose", 0, "done"), step("outline", 3, "skipped"), step("draft", 4, "open"), step("publish", 10, "open")];
  assert.deepEqual(summarizeStoryChecklist(steps, ["choose", "outline", "draft"], 2), {
    templateVersion: 2, total: 4, open: 2, done: 1, skipped: 1, not_applicable: 0, requiredOpen: ["draft"],
  });
});

test("steps are Kanbus sub-tasks of the Story card, in template order, with their state as status", () => {
  const issues = projectStoryStepIssues("contentItem:s1", [step("draft", 4, "open", { title: "Write the draft" }), step("choose", 0, "done", { actorLabel: "AI", actorKind: "agent" })]);
  assert.deepEqual(issues.map(issue => [issue.type, issue.parent, issue.status, issue.title]), [
    ["sub-task", "contentItem:s1", "done", "choose"],
    ["sub-task", "contentItem:s1", "open", "Write the draft"],
  ]);
  assert.equal(issues[0].assignee, "AI (agent)");
  assert.deepEqual(issues.map(issue => issue.priority), [2, 1], "a priority names the state");
});

test("who and when read in plain words", () => {
  assert.equal(stepActorText({ actorKind: "agent", actorLabel: "AI" }), "AI (agent)");
  assert.equal(stepActorText({ actorKind: "agent", actorLabel: "Claude", onBehalfOf: "Ryan" }), "Claude (agent, on the instruction of Ryan)");
  assert.equal(stepActorText({ actorKind: "person", actorLabel: "Ryan" }), "Ryan");
  assert.equal(stepActorText({ actorKind: "system", actorLabel: "evidence" }), "evidence");
  assert.equal(stepActorText({}), "");
  assert.equal(skipVersionText({ state: "skipped", storyVersion: 3, changeKind: "picture_only" }), "Skipped on v3 (picture only): ");
  assert.equal(skipVersionText({ state: "not_applicable", storyVersion: 3 }), "Reason: ");
  assert.equal(formatStepTime("2026-11-07T10:00:00.000Z"), "7 Nov 2026, 10:00 UTC");
  assert.equal(formatStepTime(null), "");
  assert.equal(formatStepTime("nonsense"), "");
});

test("a board card carries the checklist counts of its Story, and a Story without them has none", () => {
  const [withChecklist, without] = projectContentItemBoard({
    contentItemVersions: [
      { id: "s1-v1", lineageId: "s1", versionNumber: 1, stage: "review", type: "article", status: "draft", slug: "a", title: "A", metadata: JSON.stringify({ checklist: summary }) },
      { id: "s2-v1", lineageId: "s2", versionNumber: 1, stage: "review", type: "article", status: "draft", slug: "b", title: "B", metadata: "{}" },
    ],
  });
  assert.deepEqual(withChecklist.checklist, summary);
  assert.equal("checklist" in without, false);
});

test("every preview Story carries a checklist summary that matches its panel's steps", () => {
  for (const version of createLocalPreviewContentItemVersions()) {
    const steps = createLocalPreviewStoryChecklist(version.lineageId);
    const carried = storyChecklistSummary(version.metadata);
    assert.ok(carried, `${version.lineageId} has a summary`);
    assert.equal(steps.length, carried.total);
    assert.equal(steps.filter(item => item.state === "done").length, carried.done);
    assert.equal(steps.filter(item => item.state === "skipped").length, carried.skipped);
  }
});

test("a reason or findings note is stored with every skipped, not-applicable and review step that is done", () => {
  for (const version of createLocalPreviewContentItemVersions()) {
    for (const item of createLocalPreviewStoryChecklist(version.lineageId)) {
      if (item.state === "skipped" || item.state === "not_applicable") assert.ok(item.reason, `${item.id} has a reason`);
      if (item.state === "done" && item.stepKey.startsWith("review_")) assert.ok(item.note, `${item.id} has findings`);
    }
  }
});

test("a step is read from the sub-task Item: the newest version is the step, its entry says who and when", () => {
  const meta = (state: string, entry: Record<string, unknown>) => JSON.stringify({ checklist: { stepKey: "review_search", stepOrder: 8, templateVersion: 2, command: "papyrus stories steps complete s1 --step review_search", entry: { state, ...entry } } });
  const items = [
    { id: "step-s1-review_search-v2", lineageId: "step-s1-review_search", versionNumber: 2, type: "sub-task", status: "done", title: "Reviewed for search", parentLineageId: "s1", versionCreatedAt: "2026-11-07T10:00:00Z",
      metadata: meta("done", { at: "2026-11-07T10:00:00Z", actorKind: "person", actorLabel: "Ryan", note: "Reads well in results." }) },
    { id: "step-s1-review_search-v1", lineageId: "step-s1-review_search", versionNumber: 1, type: "sub-task", status: "open", title: "Reviewed for search", parentLineageId: "s1", metadata: meta("open", { at: "2026-11-01T09:00:00Z", actorKind: "system", actorLabel: "Automatically, from the template" }) },
    { id: "story-v1", lineageId: "story", versionNumber: 1, type: "article", status: "draft", title: "Not a step", parentLineageId: null },
  ];
  const [only, ...rest] = storyStepsFromItems(items);
  assert.equal(rest.length, 0, "only sub-tasks are steps");
  assert.deepEqual([only.id, only.stepKey, only.state, only.actorLabel, only.note, only.storyLineageId], ["step-s1-review_search", "review_search", "done", "Ryan", "Reads well in results.", "s1"]);
});

test("a step's own stored flag says whether done needs a note: a site-defined step is read as the record says, an older record as unknown", () => {
  const item = (key: string, checklist: Record<string, unknown>) => ({ id: `step-s1-${key}-v1`, lineageId: `step-s1-${key}`, versionNumber: 1, type: "sub-task", status: "open", title: key, parentLineageId: "s1", metadata: JSON.stringify({ checklist: { stepKey: key, stepOrder: 1, ...checklist } }) });
  const steps = Object.fromEntries(storyStepsFromItems([item("legal_read", { manual: true }), item("tidy", { manual: false }), item("old", {})]).map(step => [step.stepKey, step.manual]));
  assert.deepEqual(steps, { legal_read: true, tidy: false, old: null });
  assert.match(stepChangeProblem(steps.legal_read, "done", {}) ?? "", /note/i, "a site's own manual step needs its findings note");
  assert.equal(stepChangeProblem(steps.tidy, "done", {}), null);
});

test("the panel's rules are the backend's: a reason to skip or mark not applicable, findings for a review to be done", () => {
  assert.match(stepChangeProblem(false, "skipped", {}) ?? "", /why/i);
  assert.match(stepChangeProblem(false, "not_applicable", { reason: "  " }) ?? "", /why/i);
  assert.equal(stepChangeProblem(false, "skipped", { reason: "Wrote it by hand" }), null);
  assert.match(stepChangeProblem(true, "done", {}) ?? "", /note/i);
  assert.equal(stepChangeProblem(true, "done", { note: "Card reads well" }), null);
  assert.equal(stepChangeProblem(false, "done", {}), null, "a step with its own evidence needs no note");
  assert.equal(stepChangeProblem(null, "done", {}), null, "a step whose record carries no flag yet is left to the server, never to a list of keys");
  assert.equal(stepChangeProblem(true, "open", {}), null);
});

test("the preview records a change the way the backend does and refuses what it refuses", () => {
  resetLocalPreviewStoryChecklists();
  const lineage = "preview-item-lineage-review-0";
  assert.throws(() => setLocalPreviewStoryStep(lineage, "review_search", "done", {}), /note/i);
  setLocalPreviewStoryStep(lineage, "review_search", "done", { note: "Reads well" });
  const changed = createLocalPreviewStoryChecklist(lineage).find(item => item.stepKey === "review_search")!;
  assert.deepEqual([changed.state, changed.actorKind, changed.note], ["done", "person", "Reads well"]);
  resetLocalPreviewStoryChecklists();
});

test("a sub-task is never a Story: not on the board, not in a listing filter, never counted", () => {
  assert.ok(SYSTEM_ITEM_TYPES.includes("sub-task"));
  assert.equal(isStoryItemType("sub-task"), false);
  assert.equal(isStoryItemType("article"), true);
  assert.deepEqual(storyItemTypeFilter(), { and: SYSTEM_ITEM_TYPES.map(type => ({ type: { ne: type } })) });
  const cards = projectContentItemBoard({
    contentItemVersions: [
      { id: "s1-v1", lineageId: "s1", versionNumber: 1, stage: "review", type: "article", status: "draft", slug: "a", title: "A" },
      { id: "step-s1-outline-v1", lineageId: "step-s1-outline", versionNumber: 1, stage: "review", type: "sub-task", status: "open", slug: "step-s1-outline", title: "Write the outline" },
    ],
  });
  assert.deepEqual(cards.map(card => card.nativeId), ["s1"], "a step that somehow carries a stage still never becomes a card");
});

test("a step's notes are read in the order stored, newest last, and an entry without text is dropped", () => {
  const notes = storyStepNotes([
    { at: "2026-11-07T10:00:00Z", actorKind: "person", actorLabel: "Ryan", text: "First" },
    { at: "2026-11-07T11:00:00Z", actorKind: "agent", actorLabel: "AI", text: "Second\nwith two lines" },
    { at: "2026-11-07T12:00:00Z", actorKind: "person", actorLabel: "Sierra" },
    "not a note",
  ]);
  assert.deepEqual(notes.map(note => [note.actorLabel, note.text]), [["Ryan", "First"], ["AI", "Second\nwith two lines"]]);
  assert.deepEqual(storyStepNotes(undefined), []);
  const [step] = storyStepsFromItems([{ id: "step-s1-outline-v3", lineageId: "step-s1-outline", versionNumber: 3, type: "sub-task", status: "skipped", parentLineageId: "s1",
    metadata: JSON.stringify({ checklist: { stepKey: "outline", stepOrder: 3, entry: { state: "skipped", reason: "Later" }, notes } }) }]);
  assert.deepEqual([step.state, step.reason, step.notes.length], ["skipped", "Later", 2], "a note does not touch the state or the reason");
});

test("a note needs text, and the preview appends it whatever the step's state and never edits an earlier one", () => {
  resetLocalPreviewStoryChecklists();
  const lineage = "preview-item-lineage-review-0";
  const notesOf = (key: string) => createLocalPreviewStoryChecklist(lineage).find(item => item.stepKey === key)!.notes;
  assert.match(noteProblem("   ") ?? "", /note/i);
  assert.equal(noteProblem("Something"), null);
  assert.throws(() => addLocalPreviewStoryStepNote(lineage, "outline", " "), /note/i);
  const before = notesOf("outline").map(note => ({ ...note }));
  addLocalPreviewStoryStepNote(lineage, "outline", "A skipped step can take a note too");   // skipped
  addLocalPreviewStoryStepNote(lineage, "review_social", "An open step can too");
  assert.deepEqual(notesOf("outline").slice(0, before.length), before, "earlier notes are untouched");
  assert.equal(notesOf("outline").at(-1)?.text, "A skipped step can take a note too");
  assert.equal(createLocalPreviewStoryChecklist(lineage).find(item => item.stepKey === "outline")!.state, "skipped", "the state did not change");
  assert.ok(notesOf("review_people").length > VISIBLE_STEP_NOTES, "the preview has a crowded step to fold");
  resetLocalPreviewStoryChecklists();
});

/** The Story procedure (src/papyrus_content/newsroom_process.py) is the one template; the preview mirrors its live steps, so the newsroom UI and `papyrus stories procedure show` list the same ones. */
function pythonTemplate(): { version: number; steps: { key: string; title: string; status: string; optional: boolean }[] } {
  const source = readFileSync(new URL("../src/papyrus_content/newsroom_process.py", import.meta.url), "utf8");
  const version = Number(source.match(/^TEMPLATE_VERSION = (\d+)/m)?.[1]);
  const table = source.slice(source.indexOf("STEPS: tuple[Step, ...] = ("), source.indexOf("\nSTEP_BY_KEY"));
  const steps = table.split(/^    Step\(/m).slice(1).map(chunk => {
    const head = chunk.match(/^"(\w+)", "(\w+)", "((?:[^"\\]|\\.)*)", "((?:[^"\\]|\\.)*)"/);
    const flags = chunk.match(/\b(LIVE|OFF|NOT_BUILT),\s*(True|False)/);
    assert.ok(head && flags, `a Step in newsroom_process.py could not be read: ${chunk.slice(0, 60)}`);
    return { key: head[1], title: head[4], status: flags[1], optional: flags[2] === "True" };
  });
  return { version, steps };
}

test("the newsroom's checklist template lists the same live steps as the Story procedure, Illustration included", () => {
  const python = pythonTemplate();
  const live = python.steps.filter(entry => entry.status === "LIVE");
  assert.ok(live.some(entry => entry.key === "illustration" && !entry.optional), "Illustration is a live, required step");
  assert.deepEqual(PREVIEW_CHECKLIST_TEMPLATE.map(entry => [entry.key, entry.title]), live.map(entry => [entry.key, entry.title]));
  assert.deepEqual(
    PREVIEW_CHECKLIST_TEMPLATE.filter(entry => entry.required).map(entry => entry.key),
    live.filter(entry => !entry.optional && entry.key !== "publish").map(entry => entry.key),
  );
  assert.equal(PREVIEW_CHECKLIST_TEMPLATE_VERSION, python.version);
});

test("a stored Illustration step is shown like any other, and counts in the progress", () => {
  const steps = createLocalPreviewStoryChecklist("preview-item-lineage-reporting-0");   // development is still going on at reporting: the cover is open
  const illustration = steps.find(entry => entry.stepKey === "illustration");
  assert.ok(illustration, "the panel has an Illustration step");
  assert.equal(illustration.title, "Illustrate");
  assert.equal(illustration.state, "open");
  assert.equal(steps.length, PREVIEW_CHECKLIST_TEMPLATE.length - 1, "the denominator includes it (a Story past the idea stage has no coverage item)");
});

test("a stored Rated step is shown like any other, named by the command that rates the Story", () => {
  const steps = createLocalPreviewStoryChecklist("preview-item-lineage-review-0");
  const rated = steps.find(entry => entry.stepKey === "rated");
  assert.ok(rated, "the panel has a Rated step");
  assert.equal(rated.title, "Rate the Story");
  assert.equal(rated.state, "open");
  assert.match(String(rated.command), /papyrus stories set-rating preview-item-lineage-review-0 --version-id <version-id> --revision <revision> --stars/);
});

test("the claim list is read from a version's metadata: each cited sentence with its status and the line quoted from its sources", () => {
  const claims = storyClaims(JSON.stringify({ factCheckClaims: [
    { passage: "p1", text: "The order renames AI.", status: "checked", sources: [{ key: "order", label: "[@order]", primary: true, sourceKind: "government record", quote: "Agencies shall use the term Super Intelligence" }] },
    { passage: "p2", text: "Researchers disagree.", status: "unchecked", sources: [] },
    { passage: "p3", status: "checked" },
  ] }));
  assert.equal(claims.length, 2);
  assert.deepEqual(claims[0], { passage: "p1", text: "The order renames AI.", status: "checked", sources: [{ key: "order", label: "[@order]", primary: true, sourceKind: "government record", quote: "Agencies shall use the term Super Intelligence" }] });
  assert.equal(claims[1].status, "unchecked");
  assert.equal(claimsProgressText(claims), "1 of 2 cited claims checked");
  assert.equal(claimsProgressText(claims.slice(0, 1)), "1 of 1 cited claim checked");
  assert.deepEqual(storyClaims(null), []);
  assert.deepEqual(storyClaims({ checklist: summary }), []);
});

test("a Story card carries its claims, and one with none carries no claims field", () => {
  const [withClaims, without] = projectContentItemBoard({ contentItemVersions: [
    { ...createLocalPreviewContentItemVersions()[0], lineageId: "a", languageGroupId: "a", id: "a-v1", metadata: { factCheckClaims: [{ passage: "p1", text: "A claim.", status: "unchecked", sources: [] }] } },
    { ...createLocalPreviewContentItemVersions()[0], lineageId: "b", languageGroupId: "b", id: "b-v1", metadata: {} },
  ] });
  assert.equal(withClaims.claims?.[0].text, "A claim.");
  assert.equal("claims" in without, false);
});

test("the open flags are named in one sentence, and none open says nothing", () => {
  assert.equal(openFlagsSentence([]), null);
  assert.equal(openFlagsSentence([{ id: "a", policyId: "no-hype" }, { id: "b" }]), "2 open flags: no-hype, b. The step closes when each is fixed in a new checked version or dismissed with a reason.");
  assert.match(openFlagsSentence([{ id: "a", policyId: "no-hype" }]) ?? "", /^1 open flag: no-hype\./);
});

test("a dismissal needs a reason that is not only spaces", () => {
  assert.equal(dismissReasonProblem("  \n "), "A dismissal needs a reason.");
  assert.equal(dismissReasonProblem("Quoted as written."), null);
});
