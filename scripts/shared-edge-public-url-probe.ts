// Synthesizes the publication of a described site and prints the public address its functions get.
// Usage: tsx scripts/shared-edge-public-url-probe.ts '<json: {projection: object | null, edge: boolean, distribution?: {aliases: string[]}}>'
// `projection` is the site's web/projection.json (null: the site has none); `edge` puts the site behind the shared edge (`edgeDistributionArn`);
// `distribution` gives it a distribution of its own instead. Prints {publicUrl, previewDomains, error}: the content-actions function's PAPYRUS_SITE_PUBLIC_URL and the
// MCP app's `previewDomains`, built the way the site backend builds them.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { App, Stack } from "aws-cdk-lib";
import { addS3ProjectionPublication } from "../amplify/publication/s3-projection";
import { readSiteProductionUrl } from "../amplify/publication/site-urls";
import { mcpToolsOutput } from "../amplify/mcp-tools/resource";

const input = JSON.parse(process.argv[2] ?? "{}");
const edgeArn = "arn:aws:cloudfront::123456789012:distribution/E1PTZ8B9ZF9GCU";
const directory = fs.mkdtempSync(path.join(os.tmpdir(), "shared-edge-probe-"));
try {
  if (input.projection !== null && input.projection !== undefined) {
    fs.mkdirSync(path.join(directory, "web"));
    fs.writeFileSync(path.join(directory, "web", "projection.json"), JSON.stringify(input.projection));
  }
  const publication = {
    kind: "s3-projection" as const,
    staticDir: "web",
    ...(input.edge ? { edgeDistributionArn: edgeArn } : {}),
    ...(input.distribution ? { distribution: { create: true, aliases: input.distribution.aliases, certificateArn: "arn:aws:acm:us-east-1:123456789012:certificate/abc-123" } } : {}),
  };
  const stack = new Stack(new App(), "Probe", { env: { account: "123456789012", region: "us-east-1" } });
  let result: Record<string, unknown>;
  try {
    const added = addS3ProjectionPublication(stack, publication, undefined, { sharedEdgeOrigin: readSiteProductionUrl(publication.staticDir, directory) });
    const publicUrl = added.environment.PAPYRUS_SITE_PUBLIC_URL;
    const output = mcpToolsOutput({ functionArn: "arn" }, {}, undefined, publicUrl ? [publicUrl] : []);
    result = { publicUrl: publicUrl ?? null, previewDomains: (output as { previewDomains?: string[] }).previewDomains ?? [], error: null };
  } catch (error) {
    result = { publicUrl: null, previewDomains: [], error: (error as Error).message };
  }
  console.log(JSON.stringify(result));
} finally {
  fs.rmSync(directory, { recursive: true, force: true });
}
