import { build } from "esbuild";
import { mkdir, mkdtemp, rm } from "node:fs/promises";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

// Under node_modules/.cache, never in the repository root: a synth that runs beside this test scans the root and fails when a directory it listed is
// removed under it (ENOENT). Bare imports still resolve from here, up to the repository's node_modules.
const cacheDirectory = join(process.cwd(), "node_modules", ".cache");
await mkdir(cacheDirectory, { recursive: true });
const temporaryDirectory = await mkdtemp(join(cacheDirectory, "papyrus-chat-worker-integration-"));
try {
  const outputFile = join(temporaryDirectory, "test.mjs");
  await build({
    absWorkingDir: process.cwd(),
    entryPoints: ["scripts/test-papyrus-chat-worker-integration.mts"],
    outfile: outputFile,
    bundle: true,
    packages: "external",
    platform: "node",
    format: "esm",
    target: "node22",
  });
  await import(pathToFileURL(outputFile).href);
} finally {
  await rm(temporaryDirectory, { recursive: true, force: true });
}
