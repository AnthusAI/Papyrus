import { createRequire } from "node:module";
import path from "node:path";
import { pathToFileURL } from "node:url";

/**
 * One offline synthesis of a site's Amplify backend, the way `ampx pipeline-deploy` does it (the CDKDeployer in
 * @aws-amplify/backend-deployer): import amplify/backend.ts with tsx, tell the backend package to synthesize, read the cloud
 * assembly through the CDK toolkit with the same context ampx sets, and let the toolkit validate it. It stops there: no deploy,
 * no credentials, no AWS call. Everything is loaded from the site's own node_modules, so it runs the versions the site deploys with.
 * Run by `papyrus-infra backend-synth`, one process per cost tag wave (the wave is an environment variable the backend reads at import).
 */
const cwd = process.cwd();
const require = createRequire(path.join(cwd, "package.json"));
const appId = (process.env.AWS_APP_ID ?? "").trim();
const branch = (process.env.AWS_BRANCH ?? "").trim();
if (!appId || !branch) throw new Error("needs AWS_APP_ID and AWS_BRANCH.");

const importFrom = (specifier) => import(pathToFileURL(require.resolve(specifier)).href);
const { BackendLocator, CDKContextKey } = require("@aws-amplify/platform-core");
const { MemoryContext, StackSelectionStrategy, Toolkit, BaseCredentials } = await importFrom("@aws-cdk/toolkit-lib");
const { tsImport } = await importFrom("tsx/esm/api");
const { CloudAssembly } = require("aws-cdk-lib/cx-api");

const outdir = path.resolve(cwd, process.env.PAPYRUS_SYNTH_OUT || ".amplify/artifacts/cdk.out");
const messages = [];
const toolkit = new Toolkit({
  emojis: false,
  color: false,
  sdkConfig: { baseCredentials: BaseCredentials.none() },
  ioHost: {
    notify: async (message) => {
      if (message.level === "error" || message.level === "warn") messages.push(`${message.level}: ${message.message}`);
    },
    requestResponse: async (request) => request.defaultResponse,
  },
});

const entry = new BackendLocator().locate();
const source = await toolkit.fromAssemblyBuilder(
  async () => {
    await tsImport(pathToFileURL(entry).toString(), import.meta.url);
    process.emit("message", "amplifySynth", undefined);
    return new CloudAssembly(outdir);
  },
  {
    contextStore: new MemoryContext({
      [CDKContextKey.BACKEND_NAMESPACE]: appId,
      [CDKContextKey.BACKEND_NAME]: branch,
      [CDKContextKey.DEPLOYMENT_TYPE]: "branch",
    }),
    outdir,
  },
);
try {
  const assembly = await toolkit.synth(source, { stacks: { strategy: StackSelectionStrategy.ALL_STACKS } });
  const stacks = assembly.cloudAssembly.stacksRecursively;
  if (stacks.length === 0) throw new Error("the backend synthesized no stacks.");
  console.log(`synthesized ${stacks.length} stacks`);
  await assembly.dispose();
} catch (error) {
  for (const line of messages) console.error(line);
  throw error;
}
