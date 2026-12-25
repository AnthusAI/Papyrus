import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import { BUNDLE_CACHE_DIR_VARIABLE, bundleFromPip, pipInstallSteps, pipStepCacheKey } from "../amplify/functions/shared/python-bundle";

// A stand-in for `python -m pip install --target <dir> ...`: it counts its runs and leaves one file per run in the target, named by what it was asked to install.
function fakePython(directory: string, failWhen?: string): { python: string; runs: () => string[] } {
  const log = path.join(directory, "runs.log");
  const python = path.join(directory, "fake-python.sh");
  fs.writeFileSync(
    python,
    `#!/bin/sh
# $1=-m $2=pip $3=install $4=--target $5=<dir> then the pip arguments
target="$5"; shift 5
echo "$*" >> "${log}"
${failWhen ? `case "$*" in *${failWhen}*) echo broken >&2; exit 1;; esac` : ""}
name=$(echo "$*" | cksum | cut -d' ' -f1)
mkdir -p "$target/pkg-$name"
echo "$*" > "$target/pkg-$name/installed.txt"
`,
    { mode: 0o755 },
  );
  return { python, runs: () => (fs.existsSync(log) ? fs.readFileSync(log, "utf8").split("\n").filter(Boolean) : []) };
}

function environmentFor(scratch: string, python: string, extra: Record<string, string> = {}): Record<string, string | undefined> {
  return { PAPYRUS_PIP_PYTHON: python, PAPYRUS_PIP_SPEC: "papyrus-newsroom==9.9.9", ...extra };
}

function bundleDirectory(scratch: string, name: string): string {
  const directory = path.join(scratch, name);
  fs.mkdirSync(directory, { recursive: true });
  return directory;
}

// Any function directory with a handler: the bundle copies it after the pip steps.
const FUNCTION = { functionDir: "content-actions", modules: [] };

test("functions that share a pip step run it once in a process", () => {
  const scratch = fs.mkdtempSync(path.join(os.tmpdir(), "bundle-cache-test-"));
  const { python, runs } = fakePython(scratch);
  const environment = environmentFor(scratch, python);
  const first = bundleDirectory(scratch, "first");
  const second = bundleDirectory(scratch, "second");
  const third = bundleDirectory(scratch, "third");
  bundleFromPip(first, { ...FUNCTION, noDeps: true, requirements: ["PyYAML>=6"] }, environment);
  bundleFromPip(second, { ...FUNCTION, noDeps: true, requirements: ["PyYAML>=6"] }, environment);
  bundleFromPip(third, { ...FUNCTION, noDeps: true, requirements: ["Pillow>=11"] }, environment);
  // Three bundles, two requirement sets and one shared `papyrus-newsroom --no-deps` step: three pip runs, not six.
  assert.equal(runs().length, 3);
  assert.deepEqual(fs.readdirSync(first).sort(), fs.readdirSync(second).sort());
  assert.equal(fs.readdirSync(first).length, 3, "two pip trees and the handler");
  assert.notDeepEqual(fs.readdirSync(first).sort(), fs.readdirSync(third).sort());
});

test("a configured cache directory serves a later build without running pip", () => {
  const scratch = fs.mkdtempSync(path.join(os.tmpdir(), "bundle-cache-test-"));
  const { python, runs } = fakePython(scratch);
  const cache = path.join(scratch, "cache");
  const environment = environmentFor(scratch, python, { [BUNDLE_CACHE_DIR_VARIABLE]: cache });
  const options = { ...FUNCTION, requirements: ["PyYAML>=6"] };
  bundleFromPip(bundleDirectory(scratch, "build-one"), options, environment);
  assert.equal(runs().length, 1);
  assert.ok(fs.existsSync(path.join(cache, "bundle-v1")), "the finished tree is kept under the configured directory");
  // The cache survives into the next build (a new directory for the asset, the same cache): pip is not run again, and the bundle is the same.
  const again = bundleDirectory(scratch, "build-two");
  bundleFromPip(again, options, environment);
  assert.equal(runs().length, 1);
  assert.deepEqual(fs.readdirSync(again).sort(), fs.readdirSync(path.join(scratch, "build-one")).sort());
});

test("a different pip spec, requirement or interpreter is a different step", () => {
  const steps = (spec: string, requirements: string[]) => pipInstallSteps({ noDeps: false, requirements }, { PAPYRUS_PIP_SPEC: spec });
  const base = pipStepCacheKey(steps("papyrus-newsroom==1.0.0", ["a"])[0], "python3");
  assert.notEqual(base, pipStepCacheKey(steps("papyrus-newsroom==1.0.1", ["a"])[0], "python3"));
  assert.notEqual(base, pipStepCacheKey(steps("papyrus-newsroom==1.0.0", ["b"])[0], "python3"));
  assert.notEqual(base, pipStepCacheKey(steps("papyrus-newsroom==1.0.0", ["a"])[0], "python3.12"));
  assert.equal(base, pipStepCacheKey(steps("papyrus-newsroom==1.0.0", ["a"])[0], "python3"));
  const withExtra = pipInstallSteps({ noDeps: false, requirements: ["a"] }, { PAPYRUS_PIP_SPEC: "papyrus-newsroom==1.0.0", PAPYRUS_PIP_EXTRA_ARGS: "--find-links ./vendor" });
  assert.notEqual(base, pipStepCacheKey(withExtra[0], "python3"));
});

test("the pip steps are the installs the bundle always made", () => {
  const environment = { PAPYRUS_PIP_SPEC: "papyrus-newsroom==1.0.0" };
  const withDependencies = pipInstallSteps({ requirements: ["a"] }, environment);
  assert.equal(withDependencies.length, 1);
  assert.deepEqual(withDependencies[0].slice(-2), ["papyrus-newsroom==1.0.0", "a"]);
  assert.ok(withDependencies[0].includes("--only-binary=:all:") && withDependencies[0].includes("manylinux2014_aarch64") && !withDependencies[0].includes("manylinux_2_28_aarch64"));   // tiktoken 0.12 ships only manylinux_2_28 for aarch64
  const withoutDependencies = pipInstallSteps({ noDeps: true, requirements: ["a"] }, environment);
  assert.equal(withoutDependencies.length, 2);
  assert.deepEqual(withoutDependencies[0].slice(-1), ["a"]);
  assert.ok(withoutDependencies[1].includes("--no-deps"));
  assert.deepEqual(withoutDependencies[1].slice(-1), ["papyrus-newsroom==1.0.0"]);
  assert.deepEqual(pipInstallSteps({ noDeps: true }, environment).length, 1);
});

test("a pip run that fails leaves nothing in the cache for a later build to trust", () => {
  const scratch = fs.mkdtempSync(path.join(os.tmpdir(), "bundle-cache-test-"));
  const { python, runs } = fakePython(scratch, "PyYAML");
  const cache = path.join(scratch, "cache");
  const environment = environmentFor(scratch, python, { [BUNDLE_CACHE_DIR_VARIABLE]: cache });
  assert.throws(() => bundleFromPip(bundleDirectory(scratch, "broken"), { ...FUNCTION, requirements: ["PyYAML>=6"] }, environment));
  const specDirectory = path.join(cache, "bundle-v1");
  const left = fs.readdirSync(specDirectory).flatMap((spec) => fs.readdirSync(path.join(specDirectory, spec)));
  assert.deepEqual(left, []);
  assert.throws(() => bundleFromPip(bundleDirectory(scratch, "broken-again"), { ...FUNCTION, requirements: ["PyYAML>=6"] }, environment));
  assert.equal(runs().length, 2, "a failure is not cached: the next build runs pip again");
});

test("trees of other Papyrus versions and unfinished trees are removed, other files are left alone", () => {
  const scratch = fs.mkdtempSync(path.join(os.tmpdir(), "bundle-cache-test-"));
  const { python } = fakePython(scratch);
  const cache = path.join(scratch, "cache");
  const layout = path.join(cache, "bundle-v1");
  const older = path.join(layout, "spec-0123456789ab", "abc");
  fs.mkdirSync(older, { recursive: true });
  fs.writeFileSync(path.join(cache, "someone-elses-file.txt"), "keep");
  fs.mkdirSync(path.join(layout, "not-ours"), { recursive: true });
  const environment = environmentFor(scratch, python, { [BUNDLE_CACHE_DIR_VARIABLE]: cache });
  bundleFromPip(bundleDirectory(scratch, "build"), { ...FUNCTION, requirements: ["PyYAML>=6"] }, environment);
  assert.equal(fs.existsSync(path.join(layout, "spec-0123456789ab")), false);
  assert.equal(fs.existsSync(path.join(layout, "not-ours")), true);
  assert.equal(fs.readFileSync(path.join(cache, "someone-elses-file.txt"), "utf8"), "keep");
});
