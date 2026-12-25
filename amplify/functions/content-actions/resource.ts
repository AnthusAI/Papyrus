import { defineFunction } from "@aws-amplify/backend";
import { Duration } from "aws-cdk-lib";
import { Architecture, Function, Runtime } from "aws-cdk-lib/aws-lambda";
import { Construct } from "constructs";
import { execSync } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";
import type { ResolvedPlugin } from "../../plugins/registry";
import { pythonLambdaCode, type SiteBundleFile } from "../shared/python-bundle";

const dirname = path.dirname(fileURLToPath(import.meta.url));
const projectRoot = path.resolve(dirname, "../../..");

export const contentActionsRequirements = ["PyYAML>=6.0.2,<7", "citeproc-py>=0.8.2,<1", "anthus-markus==0.7.0", "latex2mathml>=3.78,<4", "Pillow>=11.3,<12", "awscrt>=0.23,<1", "humanus>=0.42.0,<0.43", "pypdf>=6.12.1,<7", "cryptography>=43,<48", "Babel>=2.14,<3"];

function installCheckoutRequirements(outputDir: string): void {
  const requirementsPath = path.join(projectRoot, "amplify/functions/content-actions/requirements.txt");
  execSync(
    `python3 -m pip install -r "${requirementsPath}" -t "${outputDir}" --no-cache-dir --platform manylinux2014_aarch64 --implementation cp --python-version 3.12 --only-binary=:all: --ignore-requires-python`,
    { cwd: projectRoot, stdio: "inherit" },
  );
}

/** Where the bundle holds the plugins' run-time settings; `papyrus_content/bundled_settings.py` reads it. */
export const CONTENT_ACTIONS_SETTINGS_FILE = "papyrus_settings.json";

/** What the content-actions bundle's settings file holds besides the plugins' settings. */
export type ContentActionsBundledPublicationSettings = { livePrefixes?: string[] };

/**
 * The settings file for the content-actions bundle, or undefined when there is nothing to put in it: each enabled plugin's
 * `contentActionsSettings` under `plugins.<name>`, and the publication's list settings under `publication`. These were environment
 * variables once, and JSON and lists there took Shipped's content-actions environment past Lambda's 4 KB cap (Papyrus 6.1.2);
 * the bundle has no such cap.
 */
export function contentActionsBundledSettings(plugins: ResolvedPlugin[], publication: ContentActionsBundledPublicationSettings = {}): SiteBundleFile | undefined {
  const pluginEntries = plugins.flatMap(({ plugin, config }) =>
    plugin.contentActionsSettings ? [[plugin.manifest.name, plugin.contentActionsSettings(config)] as const] : []);
  const document: Record<string, unknown> = {};
  if (pluginEntries.length > 0) document.plugins = Object.fromEntries(pluginEntries);
  if (publication.livePrefixes !== undefined) document.publication = { livePrefixes: publication.livePrefixes };
  if (Object.keys(document).length === 0) return undefined;
  return { content: `${JSON.stringify(document, null, 2)}\n`, to: CONTENT_ACTIONS_SETTINGS_FILE };
}

let siteFilesForNextContentActionsBundle: SiteBundleFile[] | undefined;

export function setSiteFilesForContentActionsBundle(siteFiles: SiteBundleFile[] | undefined): void {
  siteFilesForNextContentActionsBundle = siteFiles;
}

/** The site files the next content-actions bundle will hold (undefined: the bundle takes none). Read by the synth harness. */
export function siteFilesForContentActionsBundle(): SiteBundleFile[] | undefined {
  return siteFilesForNextContentActionsBundle;
}

export const contentActions = defineFunction(
  (scope: Construct) => {
    return new Function(scope, "papyrus-content-actions", {
      runtime: Runtime.PYTHON_3_12,
      architecture: Architecture.ARM_64,
      handler: "handler.handler",
      timeout: Duration.seconds(60),
      memorySize: 1024,
      code: pythonLambdaCode(
        {
          functionDir: "content-actions",
          modules: ["papyrus_content", "papyrus_knowledge_query"],
          requirements: contentActionsRequirements,
          noDeps: true,
          checkoutExtras: installCheckoutRequirements,
          ...(siteFilesForNextContentActionsBundle !== undefined ? { siteFiles: siteFilesForNextContentActionsBundle } : {}),
        },
        [
          "bash",
          "-c",
          [
            "set -euo pipefail",
            "mkdir -p /asset-output/papyrus_content /asset-output/papyrus_knowledge_query",
            "cp amplify/functions/content-actions/handler.py /asset-output/handler.py",
            "cp -R src/papyrus_content/. /asset-output/papyrus_content/",
            "cp -R src/papyrus_knowledge_query/. /asset-output/papyrus_knowledge_query/",
            "python3 -m pip install -r amplify/functions/content-actions/requirements.txt -t /asset-output --no-cache-dir",
          ].join(" && "),
        ],
      ),
    });
  },
  { resourceGroupName: "data" },
);
