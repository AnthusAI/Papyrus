// The upload view in a host fixture (PPY-c08b0b). Spec: features/mcp/upload-widget.feature.
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { mkdtemp, open, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { chromium, type Browser } from "playwright";
import { listMcpAppResources, readMcpAppResource } from "../lib/mcp/apps";
import { openHost } from "./mcp-app-host-fixture";

const ORIGIN = "https://amplify-site-papyrusmediabucket-abc123.s3.us-east-1.amazonaws.com";
const SLOT_URL = `${ORIGIN}/newsroom/payloads/item/slot-1/image_candidate_file/abc.png?X-Amz-Signature=sig`;
const html = readMcpAppResource(listMcpAppResources({ uploadOrigin: ORIGIN }).at(0)!.uri, { uploadOrigin: ORIGIN }).contents[0].text;
const commands = ["images uploads create", "images candidates create"];
const PNG = Buffer.concat([Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]), Buffer.alloc(2040, 7)]);
const opened = (availableCommands = commands) => ({ structuredContent: { ok: true, result: { upload: { story: "story-1", imageType: "cover-illustration", purpose: "The cover for the budget Story" } } }, _meta: { papyrus: { view: "upload", availableCommands } } });
const answer = (result: unknown) => ({ structuredContent: { ok: true, result } });
const refusal = (code: string, message: string) => ({ isError: true, structuredContent: { ok: false, error: { code, message, usage: "papyrus images uploads create" } } });
const slot = answer({ uploadId: "picture-upload-1", uploadUrl: SLOT_URL, requiredHeaders: { "content-type": "image/png" }, expiresAt: "2026-12-11T20:10:00Z" });

type Setup = { slotAnswer?: unknown; candidateAnswer?: unknown; putStatus?: number; putAbort?: boolean; csp?: boolean; width?: number; hostContext?: Record<string, unknown>; availableCommands?: string[] };

async function session(browser: Browser, setup: Setup = {}) {
  const written: string[][] = [];
  const puts: { url: string; headers: Record<string, string>; length: number }[] = [];
  const onToolCall = (tool: string, argv: string[]): unknown => {
    if (tool === "papyrus_write") written.push(argv);
    if (tool === "papyrus_write" && argv.slice(0, 3).join(" ") === "images uploads create") return setup.slotAnswer ?? slot;
    if (tool === "papyrus_write" && argv.slice(0, 3).join(" ") === "images candidates create") return setup.candidateAnswer ?? answer({ candidateId: "candidate-9", status: "needs_review" });
    return refusal("unexpected", `Unexpected call ${tool} ${argv.join(" ")}`);
  };
  const source = setup.csp ? html.replace("<head>", `<head><meta http-equiv="Content-Security-Policy" content="connect-src 'none'">`) : html;
  const host = await openHost(browser, source, { hostContext: setup.hostContext ?? { availableDisplayModes: ["inline", "fullscreen"], containerDimensions: { width: setup.width ?? 700 } }, toolResult: opened(setup.availableCommands), onToolCall, secure: true, width: setup.width ?? 700 });
  await host.page.context().route(`${ORIGIN}/**`, async route => {
    const request = route.request();
    const cors = { "access-control-allow-origin": "*", "access-control-allow-headers": "*", "access-control-allow-methods": "PUT" };
    if (request.method() === "OPTIONS") return route.fulfill({ status: 204, headers: cors });
    puts.push({ url: request.url(), headers: request.headers(), length: request.postDataBuffer()?.length ?? 0 });
    if (setup.putAbort) return route.abort();
    return route.fulfill({ status: setup.putStatus ?? 200, headers: cors, body: "" });
  });
  return { ...host, written, puts, commandLine: host.frame.locator("pre") };
}
const choose = (frame: ReturnType<Awaited<ReturnType<typeof session>>["page"]["frameLocator"]>, name = "cover.png", mimeType = "image/png", buffer: Buffer = PNG) => frame.locator("input[type=file]").setInputFiles({ name, mimeType, buffer });

async function main() {
  const browser = await chromium.launch({ headless: true });
  try {
    // A person drops a picture and it becomes a candidate: the hash, the slot, the PUT to the slot's address, the candidate; the agent is given the candidate id.
    const ok = await session(browser);
    const frame = ok.frame;
    await frame.getByRole("heading", { name: "Add a picture" }).waitFor();
    await frame.getByText("The cover for the budget Story").waitFor();
    await frame.getByText("Drop a picture here").waitFor();
    await choose(frame);
    await frame.getByText("cover.png").waitFor();
    await frame.getByLabel("Credit (who made it)").fill("Pat Example");
    await frame.getByLabel("Licence (optional)").fill("CC BY 4.0");
    await frame.getByLabel("Source address (optional)").fill("https://example.org/cover");
    await frame.getByRole("button", { name: "Upload picture" }).click();
    await frame.getByText(/Uploaded\. The picture is a private candidate/).waitFor();
    await frame.getByText("candidate-9").waitFor();
    assert.deepEqual(ok.written, [
      ["images", "uploads", "create", "--story=story-1", "--filename=cover.png", "--media-type=image/png", `--bytes=${PNG.length}`, `--sha256=${createHash("sha256").update(PNG).digest("hex")}`, "--image-type=cover-illustration"],
      ["images", "candidates", "create", "--story=story-1", "--image-type=cover-illustration", "--upload=picture-upload-1", "--credit=Pat Example", "--licence=CC BY 4.0", "--source-url=https://example.org/cover"],
    ]);
    assert.equal(ok.puts.length, 1, "one PUT");
    assert.equal(ok.puts[0].url, SLOT_URL);
    assert.equal(ok.puts[0].headers["content-type"], "image/png");
    assert.equal(ok.puts[0].length, PNG.length, "the body is exactly the bytes the slot was asked for");
    const calls = await ok.calls();
    assert.deepEqual(calls.filter(message => message.method === "tools/call").map(message => message.params.name), ["papyrus_write", "papyrus_write"]);
    const told = calls.filter(message => message.method === "ui/update-model-context");
    assert.equal(told.length, 1);
    assert.equal(told[0].params.structuredContent.candidateId, "candidate-9");
    assert.match(told[0].params.content[0].text, /candidate-9/);
    assert.doesNotMatch(JSON.stringify(calls), /Bearer|authorization|X-Amz-Signature=sig/i, "the host never sees the signed address's secret from the view's messages");
    await frame.getByRole("button", { name: "Add another picture" }).click();
    await frame.getByText("Drop a picture here").waitFor();
    await ok.page.close();

    // Our own picture needs no credit: the candidate is recorded with --ours.
    const ours = await session(browser);
    await choose(ours.frame);
    await ours.frame.getByRole("button", { name: "Upload picture" }).click();
    await ours.frame.getByText("Say who made the picture, or tick that it is ours.").waitFor();
    assert.equal(ours.written.length, 0, "nothing is asked of the site before the credit is given");
    await ours.frame.getByLabel("This picture is ours").check();
    await ours.frame.getByRole("button", { name: "Upload picture" }).click();
    await ours.frame.getByText(/Uploaded\./).waitFor();
    assert.deepEqual(ours.written[1], ["images", "candidates", "create", "--story=story-1", "--image-type=cover-illustration", "--upload=picture-upload-1", "--ours"]);
    await ours.page.close();

    // A picture that cannot be taken is refused in plain words before a slot is asked for.
    const early = await session(browser);
    await choose(early.frame, "notes.txt", "text/plain", Buffer.from("hello"));
    await early.frame.getByText("That file is not a PNG, JPEG, GIF, WebP, AVIF or SVG picture.").waitFor();
    // A path lets local Chromium read the same 10 MiB + 1 zero-filled PNG
    // without serializing a multi-megabyte Playwright FilePayload.
    const oversizedDir = await mkdtemp(join(tmpdir(), "papyrus-upload-limit-"));
    try {
      const oversizedPath = join(oversizedDir, "big.png");
      const file = await open(oversizedPath, "wx");
      try {
        await file.truncate(10 * 1024 * 1024 + 1);
      } finally {
        await file.close();
      }
      const chooser = early.frame.locator("input[type=file]");
      await chooser.evaluate(input => input.addEventListener("change", () => {
        const selected = (input as HTMLInputElement).files?.[0];
        if (selected) input.ownerDocument.documentElement.dataset.fixtureFile = JSON.stringify([selected.name, selected.type, selected.size]);
      }, { capture: true, once: true }));
      await chooser.setInputFiles(oversizedPath);
      assert.equal(await early.frame.locator("html").getAttribute("data-fixture-file"), JSON.stringify(["big.png", "image/png", 10 * 1024 * 1024 + 1]));
      await early.frame.getByText(/The limit is 10 MB\./).waitFor();
    } finally {
      await rm(oversizedDir, { recursive: true, force: true });
    }
    assert.equal(early.written.length, 0);
    await early.page.close();

    // The site refuses the slot: its words are shown, nothing is sent to storage, and the person can try again.
    const refused = await session(browser, { slotAnswer: refusal("forbidden", "Only staff may add pictures.") });
    await choose(refused.frame);
    await refused.frame.getByLabel("This picture is ours").check();
    await refused.frame.getByRole("button", { name: "Upload picture" }).click();
    await refused.frame.getByText("Only staff may add pictures.").waitFor();
    await refused.frame.getByRole("button", { name: "Upload picture" }).waitFor();
    assert.equal(refused.puts.length, 0);
    await refused.page.close();

    // A candidate asked for after the slot ran out is refused in the site's words; the file is not claimed to be added.
    const expired = await session(browser, { candidateAnswer: refusal("invalid_argument", "This upload slot has expired. Ask for a new one.") });
    await choose(expired.frame);
    await expired.frame.getByLabel("This picture is ours").check();
    await expired.frame.getByRole("button", { name: "Upload picture" }).click();
    await expired.frame.getByText("This upload slot has expired. Ask for a new one.").waitFor();
    assert.equal(await expired.frame.getByText(/Uploaded\./).count(), 0);
    await expired.page.close();

    // Storage answers with a refusal: the view says so and keeps the form, with no second route.
    const denied = await session(browser, { putStatus: 403 });
    await choose(denied.frame);
    await denied.frame.getByLabel("This picture is ours").check();
    await denied.frame.getByRole("button", { name: "Upload picture" }).click();
    await denied.frame.getByText(/storage refused the picture \(status 403\)/).waitFor();
    assert.equal(denied.puts.length, 1);
    assert.equal(denied.written.length, 1, "no candidate is recorded for a picture that was not stored");
    await denied.page.close();

    // A host that does not let the app reach storage (the host's policy blocks the request): the view says so and gives the command line. It makes the one attempt and no other.
    const blocked = await session(browser, { csp: true });
    await choose(blocked.frame);
    await blocked.frame.getByLabel("This picture is ours").check();
    await blocked.frame.getByRole("button", { name: "Upload picture" }).click();
    await blocked.frame.getByText("This host did not let the app reach the site’s storage.").waitFor();
    assert.equal(await blocked.commandLine.innerText(), "papyrus images candidates create --story story-1 --image-type cover-illustration --file <path to the picture> --ours");
    assert.equal(blocked.puts.length, 0);
    assert.equal(blocked.written.length, 1, "only the slot was asked for; nothing else is tried");
    assert.equal(await blocked.frame.getByRole("button", { name: "Upload picture" }).count(), 0);
    await blocked.page.close();

    // A network that drops the request is the same answer: use the command line.
    const dropped = await session(browser, { putAbort: true });
    await choose(dropped.frame);
    await dropped.frame.getByLabel("Credit (who made it)").fill("Pat Example");
    await dropped.frame.getByRole("button", { name: "Upload picture" }).click();
    await dropped.frame.getByText("The app could not reach the site’s storage from this host.").waitFor();
    assert.match(await dropped.commandLine.innerText(), /--credit "<who made it>"/);
    assert.equal(dropped.written.length, 1);
    await dropped.page.close();

    // A host without the platform's hashing cannot take the upload: the view says so before asking for anything.
    const nohash = await session(browser);
    await nohash.frame.getByRole("heading", { name: "Add a picture" }).waitFor();
    await nohash.page.frames()[1].evaluate(() => { Object.defineProperty(window.crypto, "subtle", { value: undefined, configurable: true }); });
    await choose(nohash.frame);
    await nohash.frame.getByLabel("This picture is ours").check();
    await nohash.frame.getByRole("button", { name: "Upload picture" }).click();
    await nohash.frame.getByText("This host does not let the app read the picture.").waitFor();
    assert.equal(nohash.written.length, 0);
    await nohash.page.close();

    // A site that does not serve the upload commands says so and gives the command line.
    const without = await session(browser, { availableCommands: ["images uploads create"] });
    await without.frame.getByText("This site does not offer picture uploads in the app.").waitFor();
    assert.match(await without.commandLine.innerText(), /^papyrus images candidates create --story story-1 .* --file /);
    assert.equal(await without.frame.locator("input[type=file]").count(), 0);
    await without.page.close();

    // The panel width draws the compact layout with the same controls.
    const narrow = await session(browser, { width: 380 });
    await choose(narrow.frame);
    assert.equal(await narrow.frame.locator("body").evaluate(body => body.classList.contains("compact")), true);
    await narrow.frame.getByRole("button", { name: "Upload picture" }).waitFor();
    await narrow.page.close();
    console.log("mcp app upload view: ok");
  } finally { await browser.close(); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
