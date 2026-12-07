import { AssetHashType, DockerImage } from "aws-cdk-lib";
import { Code, Runtime } from "aws-cdk-lib/aws-lambda";
import { createHash } from "node:crypto";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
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
  /** Copy `<cwd>/corpora/*.yml` into the asset (publication-owned steering config). */
  corpora?: boolean;
  /** Site repo files copied into the asset; `from` is relative to the current working directory, `to` to the asset root. A directory is copied recursively. */
  siteFiles?: SiteBundleFile[];
};

export type SiteBundleFile = { from: string; to: string };

function isBytecodeArtifact(sourcePath: string): boolean {
  return sourcePath.split(path.sep).includes("__pycache__") || sourcePath.endsWith(".pyc");
}

export function copySiteFiles(outputDir: string, siteFiles: SiteBundleFile[] | undefined): void {
  for (const siteFile of siteFiles ?? []) {
    const sourcePath = path.resolve(process.cwd(), siteFile.from);
    if (!fs.existsSync(sourcePath)) throw new Error(`Site file to bundle does not exist: ${siteFile.from}`);
    const destinationPath = path.join(outputDir, siteFile.to);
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
    const sourcePath = path.resolve(process.cwd(), siteFile.from);
    hash.update(`${siteFile.to}\0`);
    if (!fs.existsSync(sourcePath)) continue;
    for (const filePath of listFilesRecursively(sourcePath)) {
      hash.update(`${path.relative(sourcePath, filePath)}\0`);
      hash.update(fs.readFileSync(filePath));
    }
  }
  return hash.digest("hex").slice(0, 16);
}

function pipSpec(): string {
  return (process.env.PAPYRUS_PIP_SPEC ?? "").trim() || `papyrus-newsroom==${toPep440(papyrusVersion())}`;
}

/** What the first pip install gets: `papyrus-newsroom` with its dependencies, plus the function's own requirements. Empty means skip it. */
export function firstPipRequirements(options: Pick<PythonBundleOptions, "noDeps" | "requirements">): string[] {
  return [...(options.noDeps ? [] : [pipSpec()]), ...(options.requirements ?? [])];
}

function bundleFromPip(outputDir: string, options: PythonBundleOptions): void {
  const extra = (process.env.PAPYRUS_PIP_EXTRA_ARGS ?? "").trim().split(/\s+/).filter(Boolean);
  const python = (process.env.PAPYRUS_PIP_PYTHON ?? "python3").trim();
  const requirements = firstPipRequirements(options);
  if (requirements.length > 0) {
    execFileSync(
      python,
      [
        "-m", "pip", "install",
        "--target", outputDir,
        "--no-cache-dir",
        "--platform", "manylinux2014_aarch64",
        "--implementation", "cp",
        "--python-version", "3.12",
        "--only-binary=:all:",
        // Older pip (e.g. a Python 3.9 build image) checks Requires-Python against the host interpreter, not --python-version.
        "--ignore-requires-python",
        ...extra,
        ...requirements,
      ],
      { stdio: "inherit" },
    );
  }
  if (options.noDeps) {
    execFileSync(
      python,
      [
        "-m", "pip", "install",
        "--target", outputDir,
        "--no-cache-dir",
        "--no-deps",
        "--platform", "manylinux2014_aarch64",
        "--implementation", "cp",
        "--python-version", "3.12",
        "--only-binary=:all:",
        "--ignore-requires-python",
        ...extra,
        pipSpec(),
      ],
      { stdio: "inherit" },
    );
  }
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
    fs.cpSync(path.join(packageRoot, "src", moduleName), path.join(outputDir, moduleName), { recursive: true });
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
 * It is the render-code hash (`render-code-hash.mjs`: the handler, the `src/` modules it bundles and `requirements.txt`) plus the function's requirements list.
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
    ...(packageMode
      ? {
          assetHashType: AssetHashType.CUSTOM,
          assetHash: `${options.functionDir}:${pipSpec()}:${(options.requirements ?? []).join(",")}${siteFilesSuffix}`
            .replace(/[^a-zA-Z0-9._:=,-]/g, "_"),
        }
      : hasSiteFiles
        ? { assetHashType: AssetHashType.OUTPUT }
        : options.checkoutExtras
          ? {}
          : { assetHashType: AssetHashType.CUSTOM, assetHash: checkoutBundleInputsHash(options) }),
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
