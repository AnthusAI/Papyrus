import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { COST_TAG_WAVE_VARIABLE } from "./backend-deploy.mjs";

/**
 * papyrus-infra backend-synth: the part of `papyrus-infra backend-deploy` that can fail before anything is deployed, run with no
 * AWS credentials and no deploy. CI runs it so a backend that cannot synthesize fails the pull request, not the Amplify build
 * seven minutes in. It synthesizes the backend the way each deploy pass does: once for the release (no cost tag wave) and once
 * with every cost tag wave ("all", the most the tags add), each in a process of its own because the wave is read at import time.
 * The environment is the one Amplify gives the build: the variables the app shell sets from infra/site.json (readSiteBuildEnvironment). The app id and branch are only names that ampx writes into the stack names, so they default to placeholders.
 */
export const SYNTH_WAVES = [null, "all"];
const INFRA_BIN = fileURLToPath(new URL("../bin/papyrus-infra.mjs", import.meta.url));
const PLACEHOLDER = "synth-check";
const PLACEHOLDER_ACCOUNT = "111122223333";
const WORKER = fileURLToPath(new URL("./backend-synth-worker.mjs", import.meta.url));

/** A template value as text: strings as they are, Fn::Join joined, the partition "aws", and any other reference (an ID CloudFormation would assign) a placeholder. */
export function resolveTemplateValue(value, appId = PLACEHOLDER) {
  if (typeof value === "string") return value;
  if (value?.Ref === "AWS::Partition") return "aws";
  if (Array.isArray(value?.["Fn::Join"])) {
    const [separator, parts] = value["Fn::Join"];
    return parts.map((part) => resolveTemplateValue(part, appId)).join(separator);
  }
  return value?.["Fn::GetAtt"]?.[1] === "AppId" ? appId : PLACEHOLDER;
}

/** The environment variables an Amplify build has: the ones the app shell puts on the app and its branch (infra/site.json, cms.environment and the features it turns on). */
export function amplifyBuildEnvironment(template, appId = PLACEHOLDER) {
  const found = {};
  for (const resource of Object.values(template.Resources ?? {})) {
    if (resource.Type !== "AWS::Amplify::App" && resource.Type !== "AWS::Amplify::Branch") continue;
    for (const { Name, Value } of resource.Properties?.EnvironmentVariables ?? []) {
      let text = resolveTemplateValue(Value, appId);
      // A role or resource ARN the build gets from CloudFormation: a well formed one, so code that parses it still runs.
      if (/_ARN$/.test(Name) && !/^arn:/.test(text)) text = `arn:aws:iam::${PLACEHOLDER_ACCOUNT}:role/${PLACEHOLDER}`;
      found[Name] = text;
    }
  }
  return found;
}

/** Synthesizes the site's app shell (offline, placeholder account) to learn the build's environment. A site with no infra/site.json has none to add. */
export function readSiteBuildEnvironment({ cwd, appId, run = spawnSync } = {}) {
  const site = path.join(cwd, "infra", "site.json");
  if (!fs.existsSync(site)) return {};
  const out = fs.mkdtempSync(path.join(os.tmpdir(), "papyrus-synth-shell-"));
  try {
    const completed = run(process.execPath, [INFRA_BIN, "synth", "--site", site, "--out", out, "--account", PLACEHOLDER_ACCOUNT, "--region", "us-east-1"], { cwd, encoding: "utf8" });
    if (completed.status !== 0) throw new Error(`papyrus-infra synth --site infra/site.json failed: ${(completed.stderr || completed.stdout || "").trim()}`);
    const environment = {};
    for (const name of fs.readdirSync(out).filter((file) => file.endsWith(".template.json"))) {
      Object.assign(environment, amplifyBuildEnvironment(JSON.parse(fs.readFileSync(path.join(out, name), "utf8")), appId));
    }
    return environment;
  } finally {
    fs.rmSync(out, { recursive: true, force: true });
  }
}

export function synthEnvironment(wave, environment = process.env) {
  const env = { ...environment, AWS_APP_ID: environment.AWS_APP_ID?.trim() || "synth-check", AWS_BRANCH: environment.AWS_BRANCH?.trim() || "synth-check", CI: "true" };
  delete env[COST_TAG_WAVE_VARIABLE];
  if (wave !== null) env[COST_TAG_WAVE_VARIABLE] = wave;
  return env;
}

/** Runs every pass; `run(wave, env)` returns an exit status (the default runs the worker). Throws naming each pass that failed. */
export function runBackendSynthCommand({ environment = process.env, cwd = process.cwd(), run, siteEnvironment, log = (line) => console.log(line) } = {}) {
  const runPass = run ?? ((wave, env) => spawnSync(process.execPath, [WORKER], { cwd, env, stdio: "inherit" }).status ?? 1);
  // What the Amplify build would have set; anything already in the environment wins, so a run can change one setting.
  const fromSite = siteEnvironment ?? readSiteBuildEnvironment({ cwd, appId: environment.AWS_APP_ID?.trim() || PLACEHOLDER });
  const base = { ...fromSite, ...environment };
  const failed = [];
  for (const wave of SYNTH_WAVES) {
    log(`papyrus-infra backend-synth: cost tag wave ${wave ?? "none (the release only)"}`);
    if (runPass(wave, synthEnvironment(wave, base)) !== 0) failed.push(wave ?? "none");
  }
  if (failed.length) throw new Error(`the backend did not synthesize (cost tag wave ${failed.join(", ")}). ampx pipeline-deploy would fail the same way.`);
  return SYNTH_WAVES;
}
