import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import { pipInstallSteps } from "../amplify/functions/shared/python-bundle";

// Lambda refuses a function whose unzipped bundle is 262,144,000 bytes or more ("Unzipped size must be smaller than ..."), which fails the whole site backend deploy and rolls the stack back.
// `papyrus-newsroom` with its full dependency tree is about 258 MB unzipped on aarch64, so a package-mode bundle that installs it has no room: 6.26.0 added about 5 MB and the manylinux_2_28 platform
// flag about 3 MB more, and the email and Slack functions (which need only PyYAML, requests, boto3) went over. Every package-mode function therefore installs `papyrus-newsroom --no-deps`
// plus the few requirements its handler imports. The one function that needs the whole tree is named here, and the next test measures it.
const LAMBDA_UNZIPPED_LIMIT_BYTES = 262_144_000;
const FULL_DEPENDENCY_TREE_FUNCTIONS = new Set(["mcp-tools"]);
const root = path.resolve(import.meta.dirname, "..");

function sourceFiles(directory: string): string[] {
  return fs.readdirSync(directory, { withFileTypes: true }).flatMap((entry) => {
    const full = path.join(directory, entry.name);
    if (entry.isDirectory()) return entry.name === "node_modules" || entry.name.startsWith(".") ? [] : sourceFiles(full);
    return /\.ts$/.test(entry.name) && !/\.(test|check)\.ts$/.test(entry.name) && !full.endsWith("shared/python-bundle.ts") ? [full] : [];
  });
}

/** Every `pythonLambdaCode({ functionDir: ..., ... }, [bash command])` call under amplify/: its options text and function directory. */
function bundledFunctions(): { file: string; functionDir: string; options: string }[] {
  const found: { file: string; functionDir: string; options: string }[] = [];
  for (const file of sourceFiles(path.join(root, "amplify"))) {
    const text = fs.readFileSync(file, "utf8");
    for (const match of text.matchAll(/pythonLambdaCode\(/g)) {
      const rest = text.slice(match.index);
      const options = rest.slice(0, rest.search(/["']bash["']/));
      const functionDir = /functionDir:\s*["']([^"']+)["']/.exec(options)?.[1] ?? /functionDir:\s*([A-Za-z_]+)/.exec(options)?.[1];
      if (functionDir !== undefined) found.push({ file: path.relative(root, file), functionDir, options });
    }
  }
  return found;
}

test("every function that bundles Python installs only what its handler needs, not the whole dependency tree", () => {
  const functions = bundledFunctions();
  assert.ok(functions.length >= 20, `found ${functions.length} bundled functions; the scan is broken`);
  const offenders = functions.filter(({ functionDir, options }) => !/noDeps:\s*true/.test(options) && !FULL_DEPENDENCY_TREE_FUNCTIONS.has(path.basename(functionDir)));
  assert.deepEqual(offenders.map(({ file, functionDir }) => `${functionDir} (${file})`), [], "install `papyrus-newsroom --no-deps` plus the handler's own requirements (noDeps: true)");
});

test("only a function that asks for manylinux_2_28 wheels gets them", () => {
  const withoutPlatform = pipInstallSteps({ noDeps: true, requirements: ["PyYAML>=6"] }, {}).flat();
  assert.ok(!withoutPlatform.includes("manylinux_2_28_aarch64"));
  assert.ok(withoutPlatform.includes("manylinux2014_aarch64"));
  const tiktoken = pipInstallSteps({ noDeps: true, requirements: ["tiktoken>=0.12.0,<0.13.0"], manylinux228: true }, {});
  assert.ok(tiktoken[0].includes("manylinux_2_28_aarch64"));
  // Every other function's second step (papyrus-newsroom --no-deps) stays shared between functions.
  assert.deepEqual(pipInstallSteps({ noDeps: true, requirements: ["x"] }, {})[1], pipInstallSteps({ noDeps: true, requirements: ["y"], manylinux228: true }, {})[1]);
});

test("the email and Slack functions install what their requirements.txt lists", () => {
  for (const [directory, resource] of [["email-submission-processor", "resource.ts"], ["slack-delivery", "resource.ts"]]) {
    const dir = path.join(root, "amplify/functions", directory);
    const listed = fs.readFileSync(path.join(dir, "requirements.txt"), "utf8").split("\n").map((line) => line.trim()).filter(Boolean);
    const source = fs.readFileSync(path.join(dir, resource), "utf8");
    for (const requirement of listed) assert.ok(source.includes(`"${requirement.replace(/\s+/g, "")}"`) || source.includes(`"${requirement}"`), `${directory} bundles ${requirement}`);
  }
});

// Opt-in (it downloads wheels): PAPYRUS_BUNDLE_SIZE_CHECK=1 installs each distinct requirement set the way a bundle does and checks the unzipped size, leaving 60 MB for papyrus_content and the handler.
test("the requirements of the bundled functions fit under Lambda's unzipped limit", { skip: process.env.PAPYRUS_BUNDLE_SIZE_CHECK !== "1" }, () => {
  const budget = LAMBDA_UNZIPPED_LIMIT_BYTES - 60_000_000;
  for (const { functionDir, options } of bundledFunctions()) {
    if (!/noDeps:\s*true/.test(options)) continue;
    const requirements = [...options.matchAll(/requirements:\s*\[([^\]]*)\]/g)].flatMap((m) => [...m[1].matchAll(/"([^"]+)"/g)].map((r) => r[1]));
    if (requirements.length === 0) continue;
    const target = fs.mkdtempSync(path.join(os.tmpdir(), "bundle-size-"));
    const [step] = pipInstallSteps({ noDeps: true, requirements, manylinux228: /manylinux228:\s*true/.test(options) }, {});
    execFileSync("python3", ["-m", "pip", "install", "--quiet", "--target", target, ...step], { stdio: "inherit" });
    const bytes = Number(execFileSync("sh", ["-c", `find "${target}" -type f -print0 | xargs -0 stat -f %z 2>/dev/null || find "${target}" -type f -print0 | xargs -0 stat -c %s`]).toString().split("\n").filter(Boolean).reduce((sum, n) => sum + Number(n), 0));
    fs.rmSync(target, { recursive: true, force: true });
    assert.ok(bytes < budget, `${functionDir} installs ${bytes} bytes of requirements, over the ${budget} budget`);
  }
});
