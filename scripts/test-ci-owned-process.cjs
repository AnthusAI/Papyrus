const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { spawn } = require("node:child_process");
const { performance } = require("node:perf_hooks");
const { setTimeout: delay } = require("node:timers/promises");
const { test } = require("node:test");
const { runOwned, runSiblings } = require("./ci-owned-process.cjs");

const fixture = `
const fs = require('node:fs'), {spawn} = require('node:child_process');
const [dir, level] = process.argv.slice(1);
if (level !== 'grandchild') {
  spawn(process.execPath, ['-e', process._eval, dir, level === 'parent' ? 'child' : 'grandchild'], {stdio:'ignore'});
}
process.on('SIGTERM', () => {});
fs.writeFileSync(dir + '/' + level, String(process.pid));
setInterval(() => fs.appendFileSync(dir + '/beat-' + level, '.'), 20);
setTimeout(() => process.exit(0), 5000);
`;

async function ready(dir) {
  for (let i = 0; i < 150; i++) {
    if (["parent", "child", "grandchild"].every(level => fs.existsSync(path.join(dir, "beat-" + level)))) return;
    await delay(10);
  }
  assert.fail("fixture descendants never reported ready");
}

async function exercise(action) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "papyrus-owned-child-"));
  const neighbour = spawn(process.execPath, ["-e", "setTimeout(() => {}, 5000)"], { stdio: "ignore" });
  try {
    await action(dir);
    const beats = () => ["parent", "child", "grandchild"].map(level => fs.statSync(path.join(dir, "beat-" + level)).size);
    const final = beats();
    await delay(120);
    assert.deepEqual(beats(), final, "owned descendants stopped after cleanup");
    assert.equal(neighbour.exitCode, null, "unrelated process survived");
  } finally {
    neighbour.kill();
    fs.rmSync(dir, { recursive: true, force: true });
  }
}

test("deadline terminates TERM-resistant owned parent, child and grandchild", { skip: process.platform === "win32" }, async () => {
  await exercise(async dir => {
    const stopped = assert.rejects(runOwned(process.execPath, ["-e", fixture, dir, "parent"],
      { deadline: performance.now() + 1800, grace: 100 }), /deadline exceeded/);
    await ready(dir);
    await stopped;
  });
});

test("sibling failure waits for owned sibling cleanup", { skip: process.platform === "win32" }, async () => {
  await exercise(async dir => {
    const deadline = performance.now() + 4000;
    await assert.rejects(runSiblings([
      signal => runOwned(process.execPath, ["-e", fixture, dir, "parent"], { deadline, signal, grace: 100 }),
      async () => { await ready(dir); throw new Error("other synth failed"); },
    ]), /other synth failed/);
  });
});

test("success and ordinary failure retain status and diagnostics; expired deadline never starts", async () => {
  const deadline = performance.now() + 4000;
  assert.deepEqual(await runOwned(process.execPath, ["-e", "console.log('ok')"], { deadline }), { stdout: "ok\n", stderr: "" });
  await assert.rejects(runOwned(process.execPath, ["-e", "console.error('diagnostic'); process.exit(7)"], { deadline }),
    error => error.code === 7 && error.stderr === "diagnostic\n");
  await assert.rejects(runOwned("not-run", [], { deadline: 0 }), /before spawn/);
});

test("external TERM is forwarded to detached fixture groups", { skip: process.platform === "win32" }, async () => {
  await exercise(async dir => {
    const runner = spawn(process.execPath, ["-e",
      `require(${JSON.stringify(require.resolve("./ci-owned-process.cjs"))}).runOwned(process.execPath, process.argv.slice(1), { deadline: performance.now() + 4000 }).catch(() => {});`,
      "--", "-e", fixture, dir, "parent"], { stdio: "ignore" });
    const closed = new Promise(resolve => runner.once("close", (code, signal) => resolve({ code, signal })));
    try {
      await ready(dir);
      runner.kill("SIGTERM");
      assert.deepEqual(await closed, { code: null, signal: "SIGTERM" });
    } finally {
      if (runner.exitCode === null && runner.signalCode === null) runner.kill("SIGTERM");
    }
  });
});

test("a successful fixture exit is not treated as cancellation", async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "papyrus-successful-child-"));
  const marker = path.join(dir, "completed");
  try {
    const descendant = "const fs = require('node:fs'), marker = process.argv[1]; const clock = setInterval(() => { if (fs.existsSync(marker + '.go')) { fs.writeFileSync(marker, 'done'); clearInterval(clock); } }, 10); setTimeout(() => clearInterval(clock), 12000).unref();";
    const wrapper = "const child = require('node:child_process').spawn(process.execPath, ['-e', process.argv[1], process.argv[2]], {stdio:'ignore'}); child.unref();";
    await runOwned(process.execPath, ["-e", wrapper, descendant, marker], { deadline: performance.now() + 4000 });
    assert.equal(fs.existsSync(marker), false, "wrapper succeeded before its quiet descendant");
    fs.writeFileSync(marker + ".go", "go");
    for (let i = 0; i < 1000 && !(fs.existsSync(marker) && fs.readFileSync(marker, "utf8") === "done"); i++) await delay(10);   // the quiet descendant may start late on a busy machine: wait for it, not for a fixed short time, and for its words, not only for the file (a file exists a moment before its words are written)
    assert.equal(fs.readFileSync(marker, "utf8"), "done");
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});
