import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import path from "node:path";

/**
 * Nothing a test makes may be made in the repository root: a CDK synth fingerprints asset sources that contain the root, and a directory that appears or vanishes
 * between its listing and its stat fails the synth with ENOENT (`.assignment-data-access-*` did). Temporary files belong in the OS temp directory or node_modules/.cache.
 * This reads every source that creates a temporary directory and refuses a call that does not say where; scripts/ci-local also compares the root before and after a run.
 */
const SAFE_TS = /tmpdir\(\)|os\.tmpdir|cacheDirectory|node_modules/;
const ROOT_TS = /resolve\(|cwd\(\)|packageRoot|\bREPO|__dirname|import\.meta|mkdtemp(?:Sync)?\(\s*["'`](?!\/)/;
const SAFE_PY = /^\s*(?:dir\s*=\s*(?:tmp_path|tmpdir|'\/tmp'|"\/tmp"|workroot|tempfile\.gettempdir\(\))\b)/;

/** Lines in TypeScript/JavaScript source that make a temporary directory aimed at the repository root (a relative prefix, the working directory, a resolved path) instead of the OS temp directory or the cache directory. */
export function unsafeTypeScriptTempCalls(source: string): string[] {
  return source.split("\n").filter((line) => /\bmkdtemp(?:Sync)?\(/.test(line) && !/import /.test(line) && !SAFE_TS.test(line) && ROOT_TS.test(line));
}

/** Lines in Python source that give a temporary file or directory a `dir=` that is not a test's own temporary path. */
export function unsafePythonTempCalls(source: string): string[] {
  return source.split("\n").filter((line) => {
    const call = /(?:mkdtemp|mkstemp|TemporaryDirectory|NamedTemporaryFile)\(.*?\bdir\s*=(.*?)[,)]/.exec(line);
    return call !== null && !SAFE_PY.test(`dir=${call[1].trim()}`) && /\b(REPO|ROOT|getcwd|cwd|"\."|'\.')/i.test(call[1]);
  });
}

// The detector itself.
assert.equal(unsafeTypeScriptTempCalls('mkdtempSync(join(resolve("."), ".x-"))').length, 1);
assert.equal(unsafeTypeScriptTempCalls('mkdtempSync(".x-")').length, 1);
assert.equal(unsafeTypeScriptTempCalls('mkdtempSync(path.join(os.tmpdir(), "x-"))').length, 0);
assert.equal(unsafeTypeScriptTempCalls('await mkdtemp(join(cacheDirectory, "x-"))').length, 0);
assert.equal(unsafePythonTempCalls("tempfile.mkdtemp(prefix='x', dir=REPO_ROOT)").length, 1);
assert.equal(unsafePythonTempCalls("tempfile.mkdtemp(prefix='x', dir=Path.cwd())").length, 1);
assert.equal(unsafePythonTempCalls("tempfile.mkdtemp(prefix='pp', dir='/tmp')").length, 0);
assert.equal(unsafePythonTempCalls("tempfile.mkdtemp(dir=tmp_path)").length, 0);

const root = path.resolve(import.meta.dirname, "..");
const files = execFileSync("git", ["ls-files", "-z", "--", "*.ts", "*.tsx", "*.mjs", "*.cjs", "*.js", "*.py"], { cwd: root, encoding: "utf8", maxBuffer: 1 << 26 })
  .split("\0").filter((file) => file !== "" && file !== "scripts/test-no-repo-root-temp.ts");
const offences: string[] = [];
for (const file of files) {
  let source: string;
  try { source = readFileSync(path.join(root, file), "utf8"); } catch { continue; }
  if (!/mkdtemp|mkstemp|TemporaryDirectory|NamedTemporaryFile/.test(source)) continue;
  const lines = file.endsWith(".py") ? unsafePythonTempCalls(source) : unsafeTypeScriptTempCalls(source);
  for (const line of lines) offences.push(`${file}: ${line.trim()}`);
}
assert.deepEqual(offences, [], `a temporary directory must be made in the OS temp directory or node_modules/.cache, never the repository root:\n${offences.join("\n")}`);
console.log(`no test makes a temporary directory in the repository root (${files.length} sources read)`);
