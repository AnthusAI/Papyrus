import { AssetHashType, DockerImage } from "aws-cdk-lib";
import { Code, Runtime } from "aws-cdk-lib/aws-lambda";
import { createHash } from "node:crypto";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { RENDER_CODE_HASH_FILE, renderCodeHash, renderCodeHashPath } from "./render-code-hash.mjs";

/**
 * Python Lambda bundling that works both in a Papyrus checkout and when
 * `@anthusai/papyrus` is installed from npm into a publication repo.
 *
 * - Checkout mode (`src/` exists next to `amplify/`, default in the Papyrus
 *   repo): copy `src/<module>` into the asset, as before.
 * - Package mode (no `src/`, or PAPYRUS_BUNDLE_FROM_PIP=1): the asset is
 *   `pip install papyrus-newsroom==<this package's version>` plus the
 *   function's requirements, targeted at the Lambda platform (linux aarch64,
 *   CPython 3.12, binary wheels only); the handler is copied from this package.
 *
 * PAPYRUS_PIP_EXTRA_ARGS lets a site point pip at a private index or a local
 * wheel directory (e.g. `--find-links ./vendor`).
 */
const here = path.dirname(fileURLToPath(import.meta.url));
export const packageRoot = path.resolve(here, "../../..");

export function isPackageMode(): boolean {
  if (process.env.PAPYRUS_BUNDLE_FROM_PIP === "1") return true;
  return !fs.existsSync(path.join(packageRoot, "src", "papyrus_content"));
}

/** Lockstep version: the npm package's own version is the Python pin. */
export function papyrusVersion(): string {
  const pkg = JSON.parse(fs.readFileSync(path.join(packageRoot, "package.json"), "utf8")) as { version: string };
  return pkg.version;
}

/**
 * semver -> PEP 440. `1.2.0-next.3` is not a valid Python version; Semantic
 * Release prereleases (`-next.N`) map to dev releases (`1.2.0.dev3`), which sort
 * before the final release exactly like semver prereleases do.
 */
export function toPep440(version: string): string {
  const m = /^(\d+\.\d+\.\d+)(?:-[0-9A-Za-z-]+\.(\d+))?$/.exec(version);
  if (!m) throw new Error(`Cannot map ${version} to a PEP 440 version`);
  return m[2] === undefined ? m[1] : `${m[1]}.dev${m[2]}`;
}

export type PythonBundleOptions = {
  /** Directory under `amplify/functions/` holding `handler.py`. */
  functionDir: string;
  /** `src/` modules to copy in checkout mode. */
  modules: string[];
  /** Run extra checkout-mode steps (e.g. copy corpora, pip install -r). */
  checkoutExtras?: (outputDir: string) => void;
  /** Extra pip requirements in package mode, beyond `papyrus-newsroom`. */
  requirements?: string[];
  /** Package mode: install `papyrus-newsroom` with `--no-deps`, then only `requirements`. */
  noDeps?: boolean;
  /** Also accept manylinux_2_28 wheels (Lambda's AL2023 runs them). Only for a requirement that ships nothing older (tiktoken 0.12 on aarch64): 2_28 wheels of numpy and the like are larger, and the whole bundle must stay under Lambda's 262,144,000 byte unzipped limit. */
  manylinux228?: boolean;
  /** Copy `<cwd>/corpora/*.yml` into the asset (publication-owned steering config). */
  corpora?: boolean;
  /** Site repo files copied into the asset; `from` is relative to the current working directory, `to` to the asset root. A directory is copied recursively. */
  siteFiles?: SiteBundleFile[];
};

/** A site file copied into the asset (`from`), or a file the backend generates at synth (`content`, written as it is). */
export type SiteBundleFile = { from: string; to: string } | { content: string; to: string };

/** What a checkout fingerprint never reads: dependencies, git data, build output, generated files, and bytecode with its temp files (`x.pyc.<pid>`). */
export const BUNDLE_FINGERPRINT_EXCLUDES = ["**/node_modules", ".git", ".next", ".amplify", "**/__pycache__", "**/*.pyc", "**/*.pyc.*"];

function isBytecodeArtifact(sourcePath: string): boolean {
  return sourcePath.split(path.sep).includes("__pycache__") || sourcePath.endsWith(".pyc");
}

export function copySiteFiles(outputDir: string, siteFiles: SiteBundleFile[] | undefined): void {
  for (const siteFile of siteFiles ?? []) {
    const destinationPath = path.join(outputDir, siteFile.to);
    if ("content" in siteFile) {
      fs.mkdirSync(path.dirname(destinationPath), { recursive: true });
      fs.writeFileSync(destinationPath, siteFile.content);
      continue;
    }
    const sourcePath = path.resolve(process.cwd(), siteFile.from);
    if (!fs.existsSync(sourcePath)) throw new Error(`Site file to bundle does not exist: ${siteFile.from}`);
    fs.mkdirSync(path.dirname(destinationPath), { recursive: true });
    fs.cpSync(sourcePath, destinationPath, { recursive: true, filter: (candidate) => !isBytecodeArtifact(candidate) });
  }
}

function listFilesRecursively(root: string): string[] {
  if (fs.statSync(root).isFile()) return [root];
  return fs.readdirSync(root).sort().flatMap((entry) => listFilesRecursively(path.join(root, entry)))
    .filter((candidate) => !isBytecodeArtifact(candidate));
}

export function siteFilesContentHash(siteFiles: SiteBundleFile[] | undefined): string {
  const hash = createHash("sha256");
  for (const siteFile of siteFiles ?? []) {
    hash.update(`${siteFile.to}\0`);
    if ("content" in siteFile) {
      hash.update(siteFile.content);
      continue;
    }
    const sourcePath = path.resolve(process.cwd(), siteFile.from);
    if (!fs.existsSync(sourcePath)) continue;
    for (const filePath of listFilesRecursively(sourcePath)) {
      hash.update(`${path.relative(sourcePath, filePath)}\0`);
      hash.update(fs.readFileSync(filePath));
    }
  }
  return hash.digest("hex").slice(0, 16);
}

function pipSpec(environment: Record<string, string | undefined> = process.env): string {
  return (environment.PAPYRUS_PIP_SPEC ?? "").trim() || `papyrus-newsroom==${toPep440(papyrusVersion())}`;
}

/** What the first pip install gets: `papyrus-newsroom` with its dependencies, plus the function's own requirements. Empty means skip it. */
export function firstPipRequirements(
  options: Pick<PythonBundleOptions, "noDeps" | "requirements">,
  environment: Record<string, string | undefined> = process.env,
): string[] {
  return [...(options.noDeps ? [] : [pipSpec(environment)]), ...(options.requirements ?? [])];
}

/** Where finished pip trees are kept between builds. Set it to a directory the build host's cache keeps (Amplify's `cache.paths`); without it a tree is kept for this process only. */
export const BUNDLE_CACHE_DIR_VARIABLE = "PAPYRUS_BUNDLE_CACHE_DIR";
const BUNDLE_CACHE_LAYOUT = "bundle-v1";
// --no-compile: pip would otherwise write `.pyc` files made by the BUILD host's Python into the bundle. That is not Lambda's CPython 3.12 (an Amplify build image runs an older one), so
// Lambda never loads them, and they were about 59 MB of the 218 MB mcp-tools tree: the margin that 6.32.0's MoM deploy ran out of ("Unzipped size must be smaller than 262144000 bytes").
const PIP_TARGET_FLAGS = ["--no-compile", "--implementation", "cp", "--python-version", "3.12", "--only-binary=:all:"];
// manylinux2014 is the default for every bundle: the 2_28 wheels of numpy and others are larger (about 3.4 MB for a papyrus-newsroom tree), and a bundle with its full dependency tree sits near Lambda's 262,144,000 byte unzipped limit.
const PIP_PLATFORM_FLAGS = ["--platform", "manylinux2014_aarch64", ...PIP_TARGET_FLAGS];
// Lambda's python3.12 runtime is Amazon Linux 2023 (glibc 2.34), so manylinux_2_28 wheels run there too; tiktoken 0.12 ships only those for aarch64.
const PIP_PLATFORM_FLAGS_228 = ["--platform", "manylinux2014_aarch64", "--platform", "manylinux_2_28_aarch64", ...PIP_TARGET_FLAGS];

/**
 * The pip runs a package-mode bundle is made of, as the arguments after `pip install --target <dir>`. One run installs `papyrus-newsroom` with its dependencies and
 * the function's requirements; a `noDeps` function installs its requirements, then `papyrus-newsroom` alone. Each run is a step of its own so that two functions
 * that share a step (every `noDeps` function shares the second) share its result.
 */
export function pipInstallSteps(
  options: Pick<PythonBundleOptions, "noDeps" | "requirements" | "manylinux228">,
  environment: Record<string, string | undefined> = process.env,
): string[][] {
  const extra = (environment.PAPYRUS_PIP_EXTRA_ARGS ?? "").trim().split(/\s+/).filter(Boolean);
  // Older pip (e.g. a Python 3.9 build image) checks Requires-Python against the host interpreter, not --python-version.
  const common = ["--no-cache-dir", ...(options.manylinux228 ? PIP_PLATFORM_FLAGS_228 : PIP_PLATFORM_FLAGS), "--ignore-requires-python", ...extra];
  const steps: string[][] = [];
  const requirements = firstPipRequirements(options, environment);
  if (requirements.length > 0) steps.push([...common, ...requirements]);
  if (options.noDeps) steps.push(["--no-cache-dir", "--no-deps", ...PIP_PLATFORM_FLAGS, "--ignore-requires-python", ...extra, pipSpec(environment)]);
  return steps;
}

/** What decides the files a pip step leaves behind: the step's arguments and the interpreter that runs pip, never the target directory. */
export function pipStepCacheKey(step: string[], python: string): string {
  return createHash("sha256").update(JSON.stringify({ layout: BUNDLE_CACHE_LAYOUT, python, step })).digest("hex").slice(0, 32);
}

let processCacheRoot: string | undefined;
const prunedCacheRoots = new Set<string>();

function bundleCacheRoot(environment: Record<string, string | undefined>): { root: string; persistent: boolean } {
  const configured = (environment[BUNDLE_CACHE_DIR_VARIABLE] ?? "").trim();
  if (configured !== "") return { root: path.resolve(configured), persistent: true };
  if (processCacheRoot === undefined) {
    const created = fs.mkdtempSync(path.join(os.tmpdir(), "papyrus-bundle-"));
    process.once("exit", () => fs.rmSync(created, { recursive: true, force: true }));
    processCacheRoot = created;
  }
  return { root: processCacheRoot, persistent: false };
}

/**
 * Trees of other Papyrus versions, and half-written ones a killed build left behind, are removed once per process, so a cache that outlives many releases does not
 * grow without end. Only names this module makes are touched: the directory is the build host's, and may hold other things.
 */
function pruneBundleCache(layoutDir: string, currentSpecDir: string): void {
  if (prunedCacheRoots.has(layoutDir) || !fs.existsSync(layoutDir)) return;
  prunedCacheRoots.add(layoutDir);
  for (const entry of fs.readdirSync(layoutDir)) {
    if (/^spec-[0-9a-f]{12}$/.test(entry) && entry !== path.basename(currentSpecDir)) fs.rmSync(path.join(layoutDir, entry), { recursive: true, force: true });
  }
  if (!fs.existsSync(currentSpecDir)) return;
  for (const entry of fs.readdirSync(currentSpecDir)) {
    if (/\.partial-/.test(entry)) fs.rmSync(path.join(currentSpecDir, entry), { recursive: true, force: true });
  }
}

/**
 * Installs one pip step into `outputDir`, from the cache when this exact step was installed before. A step is added to the cache only after pip finished, by a
 * rename, so an interrupted run leaves nothing a later one could take for a complete tree. What is cached is only what pip wrote; the handler, the site files and
 * the corpora are added to the bundle afterwards, as before. The CDK asset hash does not depend on the contents (it names the spec and the requirements), so a hit
 * reproduces the bundle a build with the same hash would have made.
 */
function installPipStep(
  outputDir: string,
  step: string[],
  python: string,
  environment: Record<string, string | undefined>,
): void {
  const { root } = bundleCacheRoot(environment);
  const specDir = path.join(root, BUNDLE_CACHE_LAYOUT, `spec-${createHash("sha256").update(pipSpec(environment)).digest("hex").slice(0, 12)}`);
  pruneBundleCache(path.dirname(specDir), specDir);
  const key = pipStepCacheKey(step, python);
  const cached = path.join(specDir, key);
  if (fs.existsSync(cached)) {
    console.log(`papyrus bundle cache: hit ${key.slice(0, 12)}`);
  } else {
    console.log(`papyrus bundle cache: miss ${key.slice(0, 12)}, running pip`);
    fs.mkdirSync(specDir, { recursive: true });
    const partial = path.join(specDir, `${key}.partial-${process.pid}-${Date.now()}`);
    fs.mkdirSync(partial);
    try {
      execFileSync(python, ["-m", "pip", "install", "--target", partial, ...step], { stdio: "inherit" });
      try {
        fs.renameSync(partial, cached);
      } catch (error) {
        // Another process finished the same step first: its tree is as good as this one.
        if (!fs.existsSync(cached)) throw error;
        fs.rmSync(partial, { recursive: true, force: true });
      }
    } catch (error) {
      fs.rmSync(partial, { recursive: true, force: true });
      throw error;
    }
  }
  fs.cpSync(cached, outputDir, { recursive: true, verbatimSymlinks: true });
}

export function bundleFromPip(outputDir: string, options: PythonBundleOptions, environment: Record<string, string | undefined> = process.env): void {
  const python = (environment.PAPYRUS_PIP_PYTHON ?? "python3").trim();
  for (const step of pipInstallSteps(options, environment)) installPipStep(outputDir, step, python, environment);
  fs.copyFileSync(
    path.join(packageRoot, "amplify/functions", options.functionDir, "handler.py"),
    path.join(outputDir, "handler.py"),
  );
  copySiteFiles(outputDir, options.siteFiles);
  if (options.corpora) {
    const corporaDir = path.join(outputDir, "corpora");
    fs.mkdirSync(corporaDir, { recursive: true });
    const sourceDir = path.join(process.cwd(), "corpora");
    if (fs.existsSync(sourceDir)) {
      for (const entry of fs.readdirSync(sourceDir)) {
        if (entry.endsWith(".yml")) fs.copyFileSync(path.join(sourceDir, entry), path.join(corporaDir, entry));
      }
    }
  }
}

export function bundleFromCheckout(outputDir: string, options: PythonBundleOptions): void {
  fs.copyFileSync(
    path.join(packageRoot, "amplify/functions", options.functionDir, "handler.py"),
    path.join(outputDir, "handler.py"),
  );
  for (const moduleName of options.modules) {
    fs.mkdirSync(path.join(outputDir, moduleName), { recursive: true });
    // Bytecode is not source: another process (a test run, a linter) writes it into `src/` at any moment, and an OUTPUT-hashed asset (the bundles with extras) would
    // take it into its hash, so two synths of the same checkout would name different assets and the cost tag waves' "changes only the stacks the plan counted" check would fail.
    fs.cpSync(path.join(packageRoot, "src", moduleName), path.join(outputDir, moduleName), { recursive: true, filter: (candidate) => !isBytecodeArtifact(candidate) });
  }
  options.checkoutExtras?.(outputDir);
  copySiteFiles(outputDir, options.siteFiles);
}

/**
 * What a checkout-mode bundle is made of, as a content hash: the function's handler and the `src/` modules it copies. Nothing else in the
 * checkout reaches the asset, so nothing else may change its hash: the default (a fingerprint of the whole checkout) moves whenever any file
 * under the root does, including files other processes write there while a template is being synthesized (`.amplify/generated`, built
 * output, editor files), and a template that moved under a synth that changed nothing fails the cost tag waves' "changes only the stacks the plan counted" check.
 */
/**
 * The asset hash of a checkout-mode bundle. A bundle with `checkoutExtras` (search-document installs PyYAML into it) used to take CDK's default, a fingerprint of the whole
 * checkout root, so any file another process wrote there while a test synthesized (pytest and its caches, a linter, a build) gave two synths of the same checkout two asset
 * names, and the cost tag waves' "changes only the stacks the plan counted" check failed on whichever nested stack held it (PPY-5e3a1b). Its inputs are the same as any
 * checkout bundle's, plus the requirements its extras install.
 */
export function checkoutAssetHash(options: Pick<PythonBundleOptions, "functionDir" | "modules" | "requirements" | "checkoutExtras">): string {
  const base = checkoutBundleInputsHash(options);
  return options.checkoutExtras ? `${base}:extras:${(options.requirements ?? []).join(",")}`.replace(/[^a-zA-Z0-9._:=,-]/g, "_") : base;
}

export function checkoutBundleInputsHash(options: Pick<PythonBundleOptions, "functionDir" | "modules">): string {
  const hash = createHash("sha256");
  const inputs = [
    path.join(packageRoot, "amplify/functions", options.functionDir, "handler.py"),
    ...options.modules.map((moduleName) => path.join(packageRoot, "src", moduleName)),
  ];
  for (const input of inputs) {
    hash.update(`${path.relative(packageRoot, input)}\0`);
    for (const filePath of listFilesRecursively(input)) {
      hash.update(`${path.relative(input, filePath)}\0`);
      hash.update(fs.readFileSync(filePath));
    }
  }
  return hash.digest("hex");
}

/**
 * What the Python code of a bundle is, as a string that changes exactly when the code the Lambda runs can change, and not when only the version number does.
 * It is the render-code hash (`render-code-hash.mjs`: the definitions of the handler's deploy-render functions and of the `src/` modules the render can name, and `requirements.txt`) plus the function's requirements list.
 * In checkout mode it is computed from the checkout. In package mode (every consumer site) it is read from the file the release shipped in the npm
 * package, computed at packaging from the same checkout inputs, so a release that does not touch the render code leaves it as it was. Without that file,
 * or when the site pins its own pip spec (the code is then not the package's), it falls back to the pip spec, which renders on every version: too often, never too rarely.
 * The post-deploy render's fingerprint reads it (`amplify/publication/render-fingerprint.ts`).
 */
export function bundleCodeFingerprint(
  options: Pick<PythonBundleOptions, "functionDir" | "modules" | "requirements">,
  where: { root: string; packageMode: boolean; pipSpec?: string } = { root: packageRoot, packageMode: isPackageMode() },
): string {
  const requirements = (options.requirements ?? []).join(",");
  if (!where.packageMode) return `render-code:${renderCodeHash(where.root, options)}:${requirements}`;
  const pinned = where.pipSpec !== undefined ? true : (process.env.PAPYRUS_PIP_SPEC ?? "").trim() !== "";
  const shipped = pinned ? undefined : shippedRenderCodeHash(where.root, options.functionDir);
  if (shipped !== undefined) return `render-code:${shipped}:${requirements}`;
  console.warn(`The render-code hash is not available (${pinned ? "PAPYRUS_PIP_SPEC is set" : `${RENDER_CODE_HASH_FILE} is missing from the package`}): the post-deploy render will run on every version of Papyrus.`);
  return `package:${where.pipSpec ?? pipSpec()}:${requirements}`;
}

function shippedRenderCodeHash(root: string, functionDir: string): string | undefined {
  try {
    const document = JSON.parse(fs.readFileSync(renderCodeHashPath(root, functionDir), "utf8")) as { hash?: unknown };
    return typeof document.hash === "string" && /^[0-9a-f]{64}$/.test(document.hash) ? document.hash : undefined;
  } catch {
    return undefined;
  }
}

/**
 * CDK Code for a Python Lambda. In package mode the asset hash is derived
 * from the pinned version and pip spec instead of hashing the package root.
 */
export function pythonLambdaCode(options: PythonBundleOptions, dockerCommand: string[]): Code {
  const packageMode = isPackageMode();
  const hasSiteFiles = (options.siteFiles ?? []).length > 0;
  const siteFilesSuffix = hasSiteFiles ? `:site-${siteFilesContentHash(options.siteFiles)}` : "";
  return Code.fromAsset(packageRoot, {
    // Where the default (a fingerprint of the checkout) is used, it walks every file under the root: node_modules (some 235,000 files, minutes of reading under load) and the
    // directories other processes write while the synth runs (`.next` from a build, `.amplify`, bytecode and its temp files). A file that vanishes between the listing and
    // the stat fails the whole synth ("ENOENT"), and none of these is ever part of a bundle: tryBundle below builds it from `src/`, the handler and the extras.
    exclude: BUNDLE_FINGERPRINT_EXCLUDES,
    ...(packageMode
      ? {
          assetHashType: AssetHashType.CUSTOM,
          assetHash: `${options.functionDir}:${pipSpec()}:${(options.requirements ?? []).join(",")}${siteFilesSuffix}`
            .replace(/[^a-zA-Z0-9._:=,-]/g, "_"),
        }
      : hasSiteFiles
        ? { assetHashType: AssetHashType.OUTPUT }
        : { assetHashType: AssetHashType.CUSTOM, assetHash: checkoutAssetHash(options) }),
    bundling: {
      image: Runtime.PYTHON_3_12.bundlingImage ?? DockerImage.fromRegistry("public.ecr.aws/sam/build-python3.12"),
      local: {
        tryBundle(outputDir: string): boolean {
          if (packageMode) bundleFromPip(outputDir, options);
          else bundleFromCheckout(outputDir, options);
          return true;
        },
      },
      command: packageMode
        ? ["bash", "-c", "echo 'Package-mode Python bundling runs locally (pip on the build host).' >&2; exit 1"]
        : dockerCommand,
    },
  });
}
