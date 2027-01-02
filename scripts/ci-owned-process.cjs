"use strict";

// CI fixtures own their POSIX process groups, never the runner's group.
const { spawn } = require("node:child_process");
const { performance } = require("node:perf_hooks");
const active = new Set();
const signals = ["SIGINT", "SIGTERM", "SIGHUP"];
const handlers = new Map(signals.map(signal => [signal, () => {
  for (const kill of active) kill("SIGKILL");
  for (const [name, handler] of handlers) process.off(name, handler);
  process.kill(process.pid, signal);
}]));

function runOwned(file, args, { cwd, env, deadline, signal, maxBuffer = 8 * 1024 * 1024, grace = 300 } = {}) {
  return new Promise((resolve, reject) => {
    if (signal?.aborted || !Number.isFinite(deadline) || deadline <= performance.now()) {
      return reject(new Error("CI fixture cancelled before spawn (deadline or abort)"));
    }
    const grouped = process.platform !== "win32";
    const child = spawn(file, args, { cwd, env, detached: grouped, stdio: ["ignore", "pipe", "pipe"] });
    const output = { stdout: "", stderr: "" };
    let failure, cleanup, timer, closed = false;
    function kill(name) {
      if (!child.pid) return;
      try { if (grouped) process.kill(-child.pid, name); else child.kill(name); }
      catch (error) { if (error.code !== "ESRCH") throw error; }
    }
    function finish(code, exitSignal) {
      clearTimeout(timer);
      signal?.removeEventListener("abort", abort);
      active.delete(kill);
      if (!active.size) for (const [name, handler] of handlers) process.off(name, handler);
      if (failure || code !== 0) {
        reject(Object.assign(failure ?? new Error(`CI fixture exited ${code ?? exitSignal}: ${file}\n${output.stderr.slice(-4000)}`),
          output, { code, signal: exitSignal }));
      } else resolve(output);
    }
    function stop(error) {
      if (failure) return;
      failure = error;
      kill("SIGTERM");
      // A root may exit before a TERM-resistant descendant. Keep group ownership
      // through escalation, and do not resolve before the direct child closes.
      cleanup = setTimeout(() => {
        kill("SIGKILL");
        cleanup = undefined;
        if (closed) finish(failure.exitCode ?? null, failure.exitSignal ?? null);
      }, grace);
    }
    function abort() { stop(new Error("CI fixture aborted")); }
    if (!active.size) for (const [name, handler] of handlers) process.on(name, handler);
    active.add(kill);
    signal?.addEventListener("abort", abort, { once: true });
    timer = setTimeout(() => stop(new Error(`CI fixture deadline exceeded: ${file}`)), Math.max(0, deadline - performance.now()));
    for (const name of ["stdout", "stderr"]) {
      child[name].setEncoding("utf8");
      child[name].on("data", chunk => {
        if (failure) return;
        output[name] += chunk;
        if (Buffer.byteLength(output[name]) > maxBuffer) stop(new Error(`CI fixture exceeded ${name} buffer`));
      });
    }
    child.on("error", error => stop(error));
    child.on("exit", (code, exitSignal) => {
      if (code !== 0) {
        const error = new Error(`CI fixture exited ${code ?? exitSignal}: ${file}\n${output.stderr.slice(-4000)}`);
        stop(Object.assign(error, { exitCode: code, exitSignal }));
      }
    });
    child.on("close", (code, exitSignal) => {
      closed = true;
      if (!cleanup) finish(code, exitSignal);
    });
  });
}

async function runSiblings(tasks, signal) {
  const group = new AbortController();
  const abort = () => group.abort();
  if (signal?.aborted) abort();
  signal?.addEventListener("abort", abort, { once: true });
  let first;
  try {
    await Promise.allSettled(tasks.map(task => Promise.resolve().then(() => task(group.signal)).catch(error => {
      first ??= error;
      abort();
    })));
    if (first) throw first;
  } finally {
    signal?.removeEventListener("abort", abort);
  }
}
module.exports = { runOwned, runSiblings };
