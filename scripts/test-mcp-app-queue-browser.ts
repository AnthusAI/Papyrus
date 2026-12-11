import assert from "node:assert/strict";
import { chromium } from "playwright";
import { listMcpAppResources, readMcpAppResource } from "../lib/mcp/apps";
import { openHost } from "./mcp-app-host-fixture";

const html = readMcpAppResource(listMcpAppResources()[0].uri).contents[0].text;
const commands = ["today", "reviews answer", "stories list", "stories show", "references show"];
const queueMeta = (words: string[] = commands) => ({ papyrus: { view: "queue", availableCommands: words } });
const review = (revision: string) => ({ kind: "review", id: "review-1", mode: "soft_review", reason: "Check the dates", subject: { type: "story", id: "s1" }, subjectWords: "story s1", raisedBy: "editor", revision });
const publishGate = { kind: "review", id: "gate-1", mode: "hard_gate", reason: "Approve publishing", subject: { type: "story", id: "s2" }, subjectWords: "story s2", raisedBy: "publish-gate", revision: "g1" };
const today = (revision: string, answered = false) => ({ structuredContent: { ok: true, result: { state: "ready", waiting: answered ? [publishGate] : [review(revision), publishGate] } }, _meta: queueMeta() });
const errorAnswer = (code: string) => ({ isError: true, structuredContent: { ok: false, error: { code, message: "Changed", usage: "papyrus reviews answer <id>" } } });

function queueHost(options: { hostContext: Record<string, unknown>; availableCommands?: string[]; width?: number }) {
  let revision = "r1", answers = 0;
  const written: string[][] = [];
  const toolCall = (tool: string, argv: string[]): unknown => {
    const words = argv.join(" ");
    if (tool === "papyrus" && words === "today") return today(revision);
    if (tool === "papyrus" && words.startsWith("stories list")) {
      const stories = { "--stage=copywriting": [{ lineageId: "d1", title: "Budget draft", stage: "copywriting", updatedAt: "2026-12-10" }], "--stage=reporting": [{ lineageId: "d3", title: "Council vote report", stage: "reporting", updatedAt: "2026-12-11" }] }[argv[2]] ?? [];
      return { structuredContent: { ok: true, result: { stories } }, _meta: queueMeta() };
    }
    if (tool === "papyrus" && words.startsWith("stories show")) return { structuredContent: { ok: true, result: { story: { id: "v1", lineageId: argv[2], title: "A Story", updatedAt: "t" } } }, _meta: { papyrus: { view: "story", availableCommands: ["stories show"] } } };
    if (tool === "papyrus_write" && words.startsWith("reviews answer")) {
      written.push(argv);
      if (++answers === 1) { revision = "r2"; return errorAnswer("stale_revision"); }
      return { structuredContent: { ok: true, result: { review: { id: "review-1", state: "answered" } } } };
    }
    return errorAnswer("unexpected");
  };
  return { written, toolCall, ...options };
}

async function main() {
  const browser = await chromium.launch({ headless: true });
  try {
    const fullscreen = queueHost({ hostContext: { availableDisplayModes: ["inline", "fullscreen"], displayMode: "inline", containerDimensions: { width: 900 } } });
    const host = await openHost(browser, html, { hostContext: fullscreen.hostContext, toolInput: { command: "today" }, toolResult: today("r1"), onToolCall: fullscreen.toolCall });
    const frame = host.frame;
    await frame.getByRole("heading", { name: "Newsroom queue" }).waitFor();
    // The view declared the modes it can be drawn in, and shows the three sections.
    const initialize = (await host.calls()).find(message => message.method === "ui/initialize");
    assert.deepEqual(initialize.params.appCapabilities, { availableDisplayModes: ["inline", "fullscreen"] });
    await frame.getByRole("heading", { name: "Needs you" }).waitFor();
    await frame.getByRole("heading", { name: "Publish approvals" }).waitFor();
    await frame.getByRole("heading", { name: "Drafts in progress" }).waitFor();
    await frame.getByText("Budget draft").waitFor();
    await frame.getByText("Council vote report").waitFor();
    // A publish approval is read here, never answered here.
    assert.equal(await frame.getByRole("button", { name: "Accept" }).count(), 1);
    await frame.getByText(/approve publishing in the newsroom/).waitFor();
    // The expand button shows because the host offers fullscreen, and asks for it from the click.
    await frame.getByRole("button", { name: "Expand" }).click();
    await frame.getByRole("button", { name: "Expand" }).waitFor({ state: "hidden" });
    assert.deepEqual((await host.calls()).find(message => message.method === "ui/request-display-mode").params, { mode: "fullscreen" });
    assert.equal(await frame.locator("body").evaluate(body => body.classList.contains("compact")), false);
    // An answer on a review that changed is refused as stale; the queue refreshes and says so; the second answer quotes the new revision.
    await frame.getByRole("button", { name: "Add a note" }).click();
    await frame.getByLabel("Add a note for the requester (optional)").fill("Ready");
    await frame.getByRole("button", { name: "Accept" }).click();
    await frame.getByText(/This review changed/).waitFor();
    await frame.getByRole("button", { name: "Add a note" }).click();
    await frame.getByLabel("Add a note for the requester (optional)").fill("Ready");
    await frame.getByRole("button", { name: "Accept" }).click();
    await frame.getByText("Answered: Accepted").waitFor();
    assert.deepEqual(fullscreen.written, [
      ["reviews", "answer", "review-1", "--revision=r1", "--decision=approve", "--feedback=Ready"],
      ["reviews", "answer", "review-1", "--revision=r2", "--decision=approve", "--feedback=Ready"],
    ]);
    const calls = await host.calls();
    assert.deepEqual(calls.filter(message => message.method === "tools/call").map(message => message.params.name).filter(name => name !== "papyrus" && name !== "papyrus_write"), []);
    // The agent is told which review was answered and how.
    const told = calls.filter(message => message.method === "ui/update-model-context");
    assert.equal(told.length, 1);
    assert.deepEqual(told[0].params.structuredContent, { reviewId: "review-1", decision: "approve" });
    assert.match(told[0].params.content[0].text, /review-1.*approve/);
    assert.doesNotMatch(JSON.stringify(calls), /Bearer|authorization/i);
    // A row opens its Story in the same view, and Back returns to the queue.
    await frame.getByRole("button", { name: "Open story" }).first().click();
    await frame.getByRole("heading", { name: "A Story" }).waitFor();
    await frame.getByRole("button", { name: "Back" }).click();
    await frame.getByRole("heading", { name: "Newsroom queue" }).waitFor();
    await host.page.close();

    // A host that offers only the inline mode: the compact layout and no expand button.
    const inline = queueHost({ hostContext: { availableDisplayModes: ["inline"], displayMode: "inline", containerDimensions: { width: 320 } }, width: 320 });
    const narrow = await openHost(browser, html, { hostContext: inline.hostContext, toolInput: { command: "today" }, toolResult: today("r1"), onToolCall: inline.toolCall, width: 320 });
    await narrow.frame.getByRole("heading", { name: "Newsroom queue" }).waitFor();
    assert.equal(await narrow.frame.locator("body").evaluate(body => body.classList.contains("compact")), true);
    assert.equal(await narrow.frame.getByRole("button", { name: "Expand" }).count(), 0);
    assert.equal(await narrow.frame.getByRole("button", { name: "Expand" }).isHidden(), true);
    await narrow.page.close();

    // A host that tells nothing about display modes draws no expand button either.
    const silent = queueHost({ hostContext: {} });
    const plain = await openHost(browser, html, { toolInput: { command: "today" }, toolResult: today("r1"), onToolCall: silent.toolCall });
    await plain.frame.getByRole("heading", { name: "Newsroom queue" }).waitFor();
    assert.equal(await plain.frame.getByRole("button", { name: "Expand" }).isHidden(), true);
    await plain.page.close();

    // A site that does not serve "reviews answer" draws no answer control, and no drafts section without "stories list".
    const without = queueHost({ hostContext: {} });
    const limited = await openHost(browser, html, { toolInput: { command: "today" }, toolResult: { ...today("r1"), _meta: queueMeta(["today", "stories show"]) }, onToolCall: without.toolCall });
    await limited.frame.getByRole("heading", { name: "Needs you" }).waitFor();
    assert.equal(await limited.frame.getByRole("button", { name: "Accept" }).count(), 0);
    assert.equal(await limited.frame.getByRole("button", { name: "Add a note" }).count(), 0);
    assert.equal(await limited.frame.getByRole("heading", { name: /Drafts in progress/ }).count(), 0);
    await limited.page.close();

    // A reviews list result draws the same queue.
    const listing = queueHost({ hostContext: {} });
    const listed = await openHost(browser, html, { toolInput: { argv: ["reviews", "list", "--subject-type=story", "--subject-id=s1", "--state=open"] }, onToolCall: listing.toolCall,
      toolResult: { structuredContent: { ok: true, result: { reviews: [{ id: "review-9", state: "open", mode: "soft_review", raisedBy: "editor", reason: "Check", subject: { type: "story", id: "s1" }, updatedAt: "u1" }] } }, _meta: queueMeta() } });
    await listed.frame.getByRole("heading", { name: "Needs you" }).waitFor();
    assert.equal(await listed.frame.getByRole("button", { name: "Accept" }).count(), 1);
    await listed.page.close();
  } finally { await browser.close(); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
