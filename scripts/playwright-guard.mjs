/**
 * Preloaded into every node test process (`node --import ./scripts/playwright-guard.mjs --test ...`): a test file can never outlive
 * its failure because a Playwright browser was left open.
 *
 * Why: many browser tests do `const browser = await chromium.launch(); const page = await browser.newPage(); ...; await page.goto(...)`
 * and only then enter `try { ... } finally { await browser.close(); }`. When anything between launch and the `try` throws (a goto that
 * exceeds its 4 s timeout on a loaded machine), the browser stays open. Its protocol pipes keep the Node event loop alive, so the file
 * reports nothing and never exits: 0 % CPU, one idle chrome-headless-shell and the tsx esbuild service, for hours.
 *
 * What it does: every browser launched through `chromium.launch` is tracked and closed (killed if the close does not finish) once the
 * file's work is over, which is when the process records a failure (a non-zero `process.exitCode`, as the scripts' final
 * `.catch` and the node:test runner do) or when the root test context ends (`after`). A browser that a test already closed is untouched.
 *
 * A file deadline backs this up for any other reason a file might never end: node's own `--test-timeout` fails a test but does not stop a
 * file whose event loop is still alive, so after PAPYRUS_TEST_FILE_DEADLINE_MS (default 10 minutes; the slowest file takes about 5 under
 * load) the process names itself on stderr and exits 1, which the runner reports as that file failing.
 */
import { createRequire } from "node:module";
import { after } from "node:test";

const CLOSE_GRACE_MS = 30_000;   // a loaded machine took over 5 s to close a browser whose tests had all passed
const FILE_DEADLINE_MS = Number(process.env.PAPYRUS_TEST_FILE_DEADLINE_MS) || 10 * 60 * 1000;
const { chromium } = createRequire(import.meta.url)("playwright");
const open = new Set();

const launch = chromium.launch.bind(chromium);
chromium.launch = async (...args) => {
  const browser = await launch(...args);
  open.add(browser);
  browser.on("disconnected", () => open.delete(browser));
  return browser;
};

async function closeLeftover() {
  const leftover = [...open];
  open.clear();
  let timer;
  const stuck = new Promise((resolve) => { timer = setTimeout(() => resolve("stuck"), CLOSE_GRACE_MS); });
  const closed = Promise.all(leftover.map((browser) => browser.close().catch(() => undefined))).then(() => "closed");
  const outcome = await Promise.race([closed, stuck]);
  clearTimeout(timer);
  if (outcome === "stuck") {
    // A browser that will not close would hold the process forever; exiting makes Playwright kill it.
    console.error(`playwright-guard: ${leftover.length} browser(s) did not close within ${CLOSE_GRACE_MS} ms; exiting`);
    process.exit(Number(process.exitCode) || 1);
  }
}

// process.exitCode is a fixed accessor, so a failure is noticed by looking at it; the timer is unref'd and never keeps a process alive.
setInterval(() => { if (open.size > 0 && process.exitCode && Number(process.exitCode) !== 0) void closeLeftover(); }, 250).unref();

after(closeLeftover);

setTimeout(() => {
  console.error(`playwright-guard: ${process.argv[1] ?? "test file"} did not finish within ${FILE_DEADLINE_MS} ms (${open.size} browser(s) open); exiting`);
  process.exit(1);
}, FILE_DEADLINE_MS).unref();
