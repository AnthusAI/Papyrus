import { AmplifyAppShellSiteConfig, hasCmsApp, hasReceiptGate, resolveCiReceiptSource, resolveCiReceiptsPath, resolveGithubRepository, resolveGithubStatusTokenParameterName, resolveStoragePreviewPrefix } from "./site-config";

export type BuildSpecAppName = "cms-production" | "cms-staging" | "reader";

export function papyrusVersionToPep440(version: string): string {
  const match = /^(\d+\.\d+\.\d+)(?:-[0-9A-Za-z-]+\.(\d+))?$/.exec(version);
  if (!match) throw new Error(`cannot map ${version} to PEP 440`);
  return match[2] === undefined ? match[1] : `${match[1]}.dev${match[2]}`;
}

function yamlScalar(command: string): string {
  const needsQuoting = /: | #|^[-?:,\[\]{}#&*!|>'"%@`]|:$/.test(command);
  return needsQuoting ? `'${command.replace(/'/g, "''")}'` : command;
}

function commandLines(commands: string[], indent: string): string[] {
  return commands.map((command) => `${indent}- ${yamlScalar(command)}`);
}

const NPM_CLEAN_INSTALL = "npm ci --cache .npm --prefer-offline";

const FRONTEND_ENVIRONMENT_CAPTURE =
  "env | grep -e '^PAPYRUS_' -e '^SITE_ENV=' -e '^NEXT_PUBLIC_' >> .env.production";

const CHECKOUT_AS_PAPYRUS_ROOT = "PAPYRUS_ROOT=\"$PWD\"";

/** The staging export reads drafts as the Amplify build role, so it declares the operator lane; the CLI's default is a signed-in person (PPY-5f119a).
 * The environment form, not `papyrus --auth iam`, so the line works with every engine version a site may pin. */
const BUILD_ROLE_LANE = "PAPYRUS_GRAPHQL_AUTH=iam";

const RUNTIME_OUTPUTS_COPY = "cp amplify_outputs.json .next/amplify_outputs.json";

function pythonProvisioningCommands(config: AmplifyAppShellSiteConfig): string[] {
  return [
    "export UV_CACHE_DIR=\"$PWD/.uv-cache\"",
    "curl -LsSf https://astral.sh/uv/install.sh | sh",
    "export PATH=\"$HOME/.local/bin:$PATH\"",
    "uv python install 3.12",
    "uv venv --python 3.12 .venv",
    `uv pip install --python .venv "papyrus-newsroom[markus]==${papyrusVersionToPep440(config.papyrusVersion)}"`,
    "export PATH=\"$PWD/.venv/bin:$PATH\"",
  ];
}

function reader(config: AmplifyAppShellSiteConfig): NonNullable<AmplifyAppShellSiteConfig["reader"]> {
  if (!config.reader) throw new Error(`site ${config.siteId} has no reader app (frontend ${config.frontend})`);
  return config.reader;
}

function stagingPreviewFor(config: AmplifyAppShellSiteConfig): { buildCommand: string; baseDirectory: string } | undefined {
  return config.cms?.stagingPreview ?? config.reader;
}

function frontendSection(preBuildCommands: string[], buildCommands: string[], artifactsDirectory: string, cachePaths: string[]): string[] {
  const lines = ["frontend:", "  phases:"];
  if (preBuildCommands.length > 0) {
    lines.push("    preBuild:", "      commands:", ...commandLines(preBuildCommands, "        "));
  }
  lines.push(
    "    build:",
    "      commands:",
    ...commandLines(buildCommands, "        "),
    "  artifacts:",
    `    baseDirectory: ${artifactsDirectory}`,
    "    files:",
    "      - '**/*'",
    "  cache:",
    "    paths:",
    ...cachePaths.map((cachePath) => `      - ${cachePath}`),
  );
  return lines;
}

// After the backend deploy (it needs the skill function's ARN from amplify_outputs.json). It skips with one log line unless the site
// enables the alexa plugin and the shared developer credentials exist, and a failure is logged, never fatal: a site's deploy
// does not depend on Amazon. A Papyrus pin without the command prints usage and falls through the same way.
const ALEXA_SKILL_SYNC = "npx papyrus-app alexa-sync || echo \"alexa-sync did not complete; the site deploy continues\"";

// After the backend deploy (it needs the GraphQL endpoint in amplify_outputs.json): register every core procedure from the Papyrus wheel and the
// site's own from its repository (papyrus-site-procedures.json at the checkout root, when the site has one) as published versions in the site's
// backend, as the build role. Unchanged procedures write nothing. Unlike the Alexa sync it is never allowed to fail quietly: a failing registration
// fails the build, so a site is not deployed with procedures that disagree with Git (features/procedure-sync.feature).
const PROCEDURE_SYNC = `${CHECKOUT_AS_PAPYRUS_ROOT} ${BUILD_ROLE_LANE} papyrus procedures seed-required`;

// Right after the procedures are registered (an agent definition names a procedure, and a definition naming one that is not registered stops the step):
// apply the agent definitions, the core ones from the Papyrus wheel and the site's own from papyrus-site-agents at the checkout root (when it has one).
// It checks every definition first (`papyrus procedures validate-definitions`'s rules), makes each the registered copy on its automation, retires one gone from Git, and
// never writes the agent policy document or adopts an automation, so a deploy cannot move a rung or a pause and a new agent arrives at `off`. Like the
// procedure sync it is never allowed to fail quietly (features/agent-sync.feature).
const AGENT_SYNC = `${CHECKOUT_AS_PAPYRUS_ROOT} ${BUILD_ROLE_LANE} papyrus procedures apply-definitions`;

// Right after the definitions are applied: make the site's schedule group agree with them (slice C1, PPY-2a53cd). Each switched-on agent that names a
// schedule gets one EventBridge Scheduler entry whose only target is the site's wake queue, and an entry no agent names is removed. It names the site by its
// brand id, the name the wake queue and the group are built from. Never allowed to fail quietly either (features/agent-sync.feature).
function scheduleSync(config: AmplifyAppShellSiteConfig): string {
  return `${CHECKOUT_AS_PAPYRUS_ROOT} ${BUILD_ROLE_LANE} papyrus procedures sync-schedules --brand ${config.brand.toLowerCase()}`;
}

// Right after the schedule group: write the site's listener index (slice B2, PPY-8a374e), the one small document the Item change feed reads to find the agents
// that listen for a change, so a change never lists the Automation table. It is derived from the same definitions, writes nothing when they have not changed,
// and holds no rung or pause. Never allowed to fail quietly either (features/agent-sync.feature).
const LISTENER_SYNC = `${CHECKOUT_AS_PAPYRUS_ROOT} ${BUILD_ROLE_LANE} papyrus procedures write-listeners`;

/** What the build log says when the bootstrap stage skips a registration step. */
export const BOOTSTRAP_STAGE_SKIP_MESSAGE =
  "Bootstrap stage (PAPYRUS_BOOTSTRAP_STAGE=1): the procedure and agent models are deferred to the second deploy, which runs this step";

/**
 * A registration step that runs only outside the bootstrap stage. The first deploy of a new site (PAPYRUS_BOOTSTRAP_STAGE=1,
 * docs/site-hosting.md) leaves the optional model groups out of the data API, the procedure models among them, so registering
 * procedures and agents then fails with an undefined GraphQL field. The second deploy, without the variable, runs the step.
 * Outside the bootstrap stage the line's exit status is the step's own, so a failing registration still fails the build.
 */
export function outsideBootstrapStage(command: string): string {
  return `if [ "\${PAPYRUS_BOOTSTRAP_STAGE:-}" = "1" ]; then echo "${BOOTSTRAP_STAGE_SKIP_MESSAGE}"; else ${command}; fi`;
}

function procedureSyncCommands(config: AmplifyAppShellSiteConfig): string[] {
  return [
    ...pythonProvisioningCommands(config),
    ...[PROCEDURE_SYNC, AGENT_SYNC, scheduleSync(config), LISTENER_SYNC].map(outsideBootstrapStage),
  ];
}

const GATE_FAILURE_MESSAGE_PREFIX = "No LeftBlock CI receipt for";

/**
 * The first commands of a private site's production build: read the GitHub status token from the SSM SecureString that
 * the app-shell stack created, ask GitHub for the combined status of $AWS_COMMIT_ID and stop before `npm ci` unless the
 * configured context is `success`. Empty for a site without `ci.gate: leftblock-receipt`, so its spec is unchanged.
 */
/**
 * `ci.receipt: "aws-ssm"`: `leftblock ci` stored the receipt of the commit as the String parameter `<receipts path>/<sha>`
 * (compact JSON with `sha` and `result`). The build reads it with its own role, so no GitHub token exists, and passes only
 * when the result is `success` for exactly $AWS_COMMIT_ID. A missing or unreadable parameter fails the same way.
 */
function ssmReceiptGateCommands(config: AmplifyAppShellSiteConfig): string[] {
  const region = config.aws?.region ?? "${AWS_REGION:-us-east-1}";
  const failureCommand = `{ echo "${GATE_FAILURE_MESSAGE_PREFIX} $AWS_COMMIT_ID: run \\\`leftblock ci\\\` and push again"; exit 1; }`;
  const check = `import json,sys; r=json.load(sys.stdin); sys.exit(0 if r.get("result")=="success" and r.get("sha")==sys.argv[1] else 1)`;
  return [
    `[ -n "\${AWS_COMMIT_ID:-}" ] || ${failureCommand}`,
    `GATE_RECEIPT=$(aws ssm get-parameter --name ${resolveCiReceiptsPath(config)}/$AWS_COMMIT_ID --query Parameter.Value --output text --region ${region} 2>/dev/null) || GATE_RECEIPT=""`,
    `printf '%s' "$GATE_RECEIPT" | python3 -c '${check}' "$AWS_COMMIT_ID" 2>/dev/null || ${failureCommand}`,
    "unset GATE_RECEIPT",
  ];
}

export function ciReceiptGateCommands(config: AmplifyAppShellSiteConfig): string[] {
  if (!hasReceiptGate(config)) return [];
  if (resolveCiReceiptSource(config) === "aws-ssm") return ssmReceiptGateCommands(config);
  const { owner, repo } = resolveGithubRepository(config);
  const context = config.ci.statusContext;
  const region = config.aws?.region ?? "${AWS_REGION:-us-east-1}";
  const failureCommand = `{ echo "${GATE_FAILURE_MESSAGE_PREFIX} $AWS_COMMIT_ID: run \\\`leftblock ci\\\` and push again"; exit 1; }`;
  return [
    `[ -n "\${AWS_COMMIT_ID:-}" ] || ${failureCommand}`,
    `GATE_TOKEN=$(aws ssm get-parameter --name ${resolveGithubStatusTokenParameterName(config)} --with-decryption --query Parameter.Value --output text --region ${region}) || { echo "Cannot read the GitHub status token from SSM; the CI receipt gate cannot run"; exit 1; }`,
    `GATE_BODY=$(curl -fsS -H "Authorization: Bearer $GATE_TOKEN" -H "Accept: application/vnd.github+json" https://api.github.com/repos/${owner}/${repo}/commits/$AWS_COMMIT_ID/status) || GATE_BODY=""`,
    `if command -v jq >/dev/null 2>&1; then GATE_STATE=$(printf '%s' "$GATE_BODY" | jq -r --arg context '${context}' '[.statuses[]? | select(.context==$context) | .state][0] // empty'); else GATE_STATE=$(printf '%s' "$GATE_BODY" | tr ',' '\\n' | awk -F'"' -v context='${context}' '/"state":/{state=$4} /"context":/{if ($4==context) {print state; exit}}'); fi`,
    `[ "\${GATE_STATE:-}" = "success" ] || ${failureCommand}`,
    "unset GATE_TOKEN GATE_BODY GATE_STATE",
  ];
}

// The pip trees the backend's Python functions are bundled from (amplify/functions/shared/python-bundle.ts). Every build installs the same pinned
// Papyrus wheel for 30-odd functions; with this directory kept in the build cache the installs run once per Papyrus version, not once per function per build.
export const BUNDLE_CACHE_DIRECTORY = ".papyrus-bundle-cache";
const BUNDLE_CACHE_EXPORT = `export PAPYRUS_BUNDLE_CACHE_DIR="$PWD/${BUNDLE_CACHE_DIRECTORY}"`;

const DEPLOY_STACK_IN_BUILD = "npx papyrus-infra deploy --site infra/site.json --only-branch main";

export function cmsProductionBuildSpec(config: AmplifyAppShellSiteConfig): string {
  const deployStackCommands = config.cms?.deployStackInBuild ? [DEPLOY_STACK_IN_BUILD] : [];
  return [
    "version: 1",
    "backend:",
    "  phases:",
    "    build:",
    "      commands:",
    ...commandLines(
      [
        ...ciReceiptGateCommands(config),
        NPM_CLEAN_INSTALL,
        ...deployStackCommands,
        BUNDLE_CACHE_EXPORT,
        // One pass per cost tag wave until the tags are complete (amplify/cost-tag-waves.ts); one pass after that.
        "npx papyrus-infra backend-deploy",
        ...procedureSyncCommands(config),
        ALEXA_SKILL_SYNC,
      ],
      "        ",
    ),
    ...frontendSection(
      [],
      [
        FRONTEND_ENVIRONMENT_CAPTURE,
        "npx papyrus-app sync && npm run build",
        ...(config.frontend === "pretext" ? [RUNTIME_OUTPUTS_COPY] : []),
      ],
      ".next",
      [".next/cache/**/*", ".npm/**/*", `${BUNDLE_CACHE_DIRECTORY}/**/*`],
    ),
  ].join("\n") + "\n";
}

export function cmsStagingBuildSpec(config: AmplifyAppShellSiteConfig): string {
  const preBuild = [NPM_CLEAN_INSTALL, "npx ampx generate outputs --branch main --app-id $AWS_APP_ID"];
  const cachePaths = [".next/cache/**/*", ".npm/**/*"];
  const preview = config.frontend === "markus-static" ? stagingPreviewFor(config) : undefined;
  if (preview !== undefined) {
    preBuild.push(
      ...pythonProvisioningCommands(config),
      `${CHECKOUT_AS_PAPYRUS_ROOT} ${BUILD_ROLE_LANE} papyrus system content export-published --drafts --out content-export --clean`,
      preview.buildCommand,
      `${CHECKOUT_AS_PAPYRUS_ROOT} papyrus system deployments upload-preview --dir ${preview.baseDirectory} --prefix ${resolveStoragePreviewPrefix(config)}`,
    );
    cachePaths.push(".uv-cache/**/*");
  }
  return [
    "version: 1",
    ...frontendSection(
      preBuild,
      [
        FRONTEND_ENVIRONMENT_CAPTURE,
        "npx papyrus-app sync && npm run build",
        RUNTIME_OUTPUTS_COPY,
      ],
      ".next",
      cachePaths,
    ),
  ].join("\n") + "\n";
}

export function readerBuildSpec(config: AmplifyAppShellSiteConfig): string {
  const readerConfig = reader(config);
  return [
    "version: 1",
    ...frontendSection(
      [
        ...ciReceiptGateCommands(config),
        ...pythonProvisioningCommands(config),
        ...(readerConfig.preBuildCommands ?? []),
        ...(readerConfig.skipContentExport ? [] : ["papyrus system content export-published --auth guest --out content-export --clean"]),
      ],
      [readerConfig.buildCommand],
      readerConfig.baseDirectory,
      [".uv-cache/**/*"],
    ),
  ].join("\n") + "\n";
}

export function buildSpecFor(config: AmplifyAppShellSiteConfig, app: BuildSpecAppName): string {
  if (app !== "reader" && !hasCmsApp(config)) throw new Error(`site ${config.siteId} has no cms app`);
  if (app === "cms-production") return cmsProductionBuildSpec(config);
  if (app === "cms-staging") return cmsStagingBuildSpec(config);
  return readerBuildSpec(config);
}
