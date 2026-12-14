/** The guard that stops a leaked Playwright browser, or any hung file, from holding a test process (and the whole ts-test group) forever. */
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("..", import.meta.url));

/** Runs a script under the guard; resolves with how it ended, or kills it after `limitMs` and says it hung. */
async function run(source: string, env: Record<string, string> = {}, limitMs = 60_000) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "playwright-guard-"));
  const file = path.join(dir, "case.mjs");
  // Resolve playwright from the repository, as the real tests do.
  fs.writeFileSync(file, source.replace("__ROOT__", JSON.stringify(root)));
  try {
    return await new Promise<{ hung: boolean; code: number | null; stderr: string }>((resolve) => {
      const child = spawn(process.execPath, ["--import", path.join(root, "scripts/playwright-guard.mjs"), file], { cwd: root, env: { ...process.env, ...env } });
      let stderr = "";
      child.stderr.on("data", (chunk) => { stderr += chunk; });
      const timer = setTimeout(() => { child.kill("SIGKILL"); resolve({ hung: true, code: null, stderr }); }, limitMs);
      child.on("close", (code) => { clearTimeout(timer); resolve({ hung: false, code, stderr }); });
    });
  } finally { fs.rmSync(dir, { recursive: true, force: true }); }
}

const requirePlaywright = `import { createRequire } from "node:module"; const { chromium } = createRequire(__ROOT__ + "/")("playwright");`;

test("a browser left open by a failed setup does not keep the file alive, and the failure is kept", async () => {
  const result = await run(`${requirePlaywright}
    void (async () => {
      const browser = await chromium.launch({ args: ["--no-proxy-server"] });
      const page = await browser.newPage();
      page.setDefaultTimeout(500);
      await page.goto("http://guard-case.test/"); // fails; the close below is never reached
      await browser.close();
    })().catch((error) => { console.error("setup failed"); process.exitCode = 1; });`);
  assert.equal(result.hung, false, "the file must exit by itself");
  assert.equal(result.code, 1, "the failure stays a failure");
  assert.match(result.stderr, /setup failed/);
});

test("a browser a test already closed is left alone and the file passes", async () => {
  const result = await run(`${requirePlaywright}
    const browser = await chromium.launch({ args: ["--no-proxy-server"] });
    await browser.close();`);
  assert.deepEqual({ hung: result.hung, code: result.code }, { hung: false, code: 0 });
});

test("a file that never finishes is stopped at its deadline and named", async () => {
  const result = await run(`setInterval(() => {}, 1000);`, { PAPYRUS_TEST_FILE_DEADLINE_MS: "1500" }, 30_000);
  assert.equal(result.hung, false, "the deadline must end the file");
  assert.equal(result.code, 1);
  assert.match(result.stderr, /case\.mjs did not finish within 1500 ms/);
});
