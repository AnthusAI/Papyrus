/**
 * The whole Amplify backend (`defineSiteBackend`, every stack and nested stack) synthesized by scripts/synth-site-backend.mts with and without
 * PAPYRUS_PERMISSIONS_BOUNDARY_NAME (infra/amplify-app-shell/features/permissions-boundary.feature). Several minutes: it is not in the `scripts/test-*`
 * glob that `npm test` runs; CI runs it as its own step (npm run test:permissions-boundary-backend-synth).
 */
import assert from "node:assert/strict";
import { performance } from "node:perf_hooks";
import { runOwned, runSiblings } from "./ci-owned-process.cjs";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { PERMISSIONS_BOUNDARY_ENV } from "../amplify/permissions-boundary";

const NAME = "acme-news-boundary";
const boundaryArn = { "Fn::Join": ["", ["arn:", { Ref: "AWS::Partition" }, ":iam::", { Ref: "AWS::AccountId" }, `:policy/${NAME}`]] };
const rolesOf = (template: any): any[] => Object.values<any>(template.Resources ?? {}).filter((resource) => resource.Type === "AWS::IAM::Role");

const synthScript = fileURLToPath(new URL("./synth-site-backend.mts", import.meta.url));
const repo = path.resolve(path.dirname(synthScript), "..");

async function synthBackend(outDirectory: string, boundary: string | undefined, deadline: number, signal: AbortSignal): Promise<void> {
  const environment: NodeJS.ProcessEnv = { ...process.env };
  delete environment[PERMISSIONS_BOUNDARY_ENV];
  if (boundary !== undefined) environment[PERMISSIONS_BOUNDARY_ENV] = boundary;
  try {
    await runOwned(process.execPath, ["--import", "tsx", synthScript, outDirectory], { cwd: repo, env: environment, deadline, signal });
  } catch (failure) {
    const error = failure as Error & { stdout?: string; stderr?: string };
    throw new Error(`backend synth (boundary ${boundary}): ${error.message}\n${((error.stdout ?? "") + (error.stderr ?? "")).slice(-4000)}`, { cause: error });
  }
}

/** Every CloudFormation template the synth wrote: the stacks' and the nested stacks'. */
function templatesIn(directory: string): { file: string; template: any }[] {
  const found: { file: string; template: any }[] = [];
  const walk = (current: string) => {
    for (const entry of fs.readdirSync(current, { withFileTypes: true })) {
      const full = path.join(current, entry.name);
      if (entry.isDirectory()) {
        if (!entry.name.startsWith("asset.")) walk(full);
      } else if (entry.name.endsWith(".json")) {
        const parsed = JSON.parse(fs.readFileSync(full, "utf8"));
        if (parsed && typeof parsed === "object" && parsed.Resources && typeof parsed.Resources === "object") found.push({ file: path.relative(directory, full), template: parsed });
      }
    }
  };
  walk(directory);
  return found;
}

test("the whole Amplify backend: every role of every stack and nested stack carries the boundary, and with it off none does", { timeout: 40 * 60 * 1000 }, async ({ signal }) => {
  const deadline = performance.now() + 40 * 60 * 1000 - 1000;
  const work = fs.mkdtempSync(path.join(os.tmpdir(), "papyrus-boundary-backend-"));
  try {
    const on = path.join(work, "on");
    const off = path.join(work, "off");
    await runSiblings([(abort: AbortSignal) => synthBackend(on, NAME, deadline, abort),
      (abort: AbortSignal) => synthBackend(off, undefined, deadline, abort)], signal);

    const onTemplates = templatesIn(on);
    assert.ok(onTemplates.length > 3, `the backend has a root template and nested stack templates (${onTemplates.length})`);
    let roles = 0;
    const files = new Set<string>();
    for (const { file, template } of onTemplates) {
      for (const role of rolesOf(template)) {
        assert.deepEqual(role.Properties.PermissionsBoundary, boundaryArn, `${file} ${JSON.stringify(role.Properties.RoleName ?? "")}`);
        roles += 1;
        files.add(file);
      }
    }
    assert.ok(roles > 20, `the backend has many roles (${roles})`);
    assert.ok(files.size > 1, `roles are spread over the root and nested stack templates (${[...files]})`);
    assert.ok(!JSON.stringify(onTemplates).match(/:iam::\d{12}:policy\/acme-news-boundary/), "no account id in the boundary's ARN");

    const offTemplates = templatesIn(off);
    assert.equal(offTemplates.length, onTemplates.length, "the same stacks");
    for (const { file, template } of offTemplates) assert.ok(!JSON.stringify(template).includes("PermissionsBoundary"), `${file} has no boundary when off`);
  } finally {
    fs.rmSync(work, { recursive: true, force: true });
  }
});
