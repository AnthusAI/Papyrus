import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { BUNDLE_CACHE_DIRECTORY, cmsProductionBuildSpec, cmsStagingBuildSpec } from "./build-specs";
import { parseSiteConfig } from "./site-config";

// Executes infra/amplify-app-shell/features/bundle-cache.feature (run through scripts/test-infra-bundle-cache.ts).
const examples = path.resolve(__dirname, "../examples");
const siteNames = fs.readdirSync(examples).filter((name) => name.endsWith(".site.json")).map((name) => name.replace(/\.site\.json$/, ""));
const backendCommands = (spec: string): string[] => {
  const lines = spec.split("\n");
  const start = lines.indexOf("    build:") + 2;
  return lines.slice(start, lines.indexOf("frontend:")).map((line) => line.trim().replace(/^- /, "").replace(/^'(.*)'$/, "$1"));
};
const cachePaths = (spec: string): string[] => {
  const lines = spec.split("\n");
  const start = lines.indexOf("  cache:") + 2;
  return lines.slice(start).map((line) => line.trim()).filter((line) => line.startsWith("- ")).map((line) => line.slice(2));
};

let checked = 0;
for (const name of siteNames) {
  const config = parseSiteConfig(JSON.parse(fs.readFileSync(path.join(examples, `${name}.site.json`), "utf8")));
  if (!config.cms) continue;
  checked += 1;
  const spec = cmsProductionBuildSpec(config);
  const commands = backendCommands(spec);

  // Scenario: The backend build keeps its bundled Python dependencies between builds
  const exported = commands.indexOf(`export PAPYRUS_BUNDLE_CACHE_DIR="$PWD/${BUNDLE_CACHE_DIRECTORY}"`);
  const deploy = commands.indexOf("npx papyrus-infra backend-deploy");
  assert.ok(exported >= 0 && deploy > exported, `${name}: the cache directory is set before the backend deploy bundles anything`);
  assert.ok(cachePaths(spec).includes(`${BUNDLE_CACHE_DIRECTORY}/**/*`), `${name}: Amplify keeps the cache directory between builds`);
  assert.ok(cachePaths(spec).includes(".npm/**/*") && cachePaths(spec).includes(".next/cache/**/*"), `${name}: the earlier cache paths stay`);

  // Scenario: The cache directory is hidden from the site's own tooling
  assert.ok(BUNDLE_CACHE_DIRECTORY.startsWith("."), "a dot directory, which TypeScript and Next.js globs do not search");

  // Scenario: The staging build, which bundles nothing, is unchanged
  const staging = cmsStagingBuildSpec(config);
  assert.ok(!staging.includes("PAPYRUS_BUNDLE_CACHE_DIR") && !cachePaths(staging).some((entry) => entry.includes(BUNDLE_CACHE_DIRECTORY)), `${name}: the staging build does not use the bundle cache`);
}
assert.ok(checked > 0, "at least one example site has a CMS");
