import { createHash } from "node:crypto";
import { bundleCodeFingerprint, siteFilesContentHash, type SiteBundleFile } from "../functions/shared/python-bundle";

/** Bump to force every site to render once on its next deploy (for an input this fingerprint cannot see). */
export const RENDER_FINGERPRINT_VERSION = 1;

/** The content-actions bundle, as the function builds it (`amplify/functions/content-actions/resource.ts`): the code the render runs. */
export const CONTENT_ACTIONS_BUNDLE = {
  functionDir: "content-actions",
  modules: ["papyrus_content", "papyrus_knowledge_query"],
} as const;

/** The environment variables the render reads besides the publication's own settings (`projection/standard/environment.py`, `projection/runtime.py`). */
export const RENDER_ENVIRONMENT_VARIABLES = ["PAPYRUS_SITE_PUBLIC_URL", "PAPYRUS_SITE_ENV", "PAPYRUS_SITE_OUTPUT_PREFIX"] as const;

export type RenderFingerprintInputs = {
  /** `bundleCodeFingerprint` of the content-actions bundle: the projector, the Markus renderer, Humanus, the knowledge code, the handler, the pinned requirements. */
  code: string;
  /** The site files bundled into the function: the site projector, and the static directory (`projection.json`, templates, styles, brand pack, interface strings). */
  siteFiles: SiteBundleFile[] | undefined;
  /** The publication settings (cache lifetimes, aliases, the projector and static directory names, reprojectOnDeploy ...). Plain configuration, never a CDK token. */
  publication: unknown;
  /** The names of the plugins the site enables and their public settings. */
  plugins: unknown;
  /** A shared stack serves many sites from the site store; it bundles no site files. */
  sharedTier: boolean;
  environment: Record<string, string | undefined>;
};

/** Object keys in order, so the same settings always hash the same. */
export function stableJson(value: unknown): string {
  if (Array.isArray(value)) return `[${value.map(stableJson).join(",")}]`;
  if (value !== null && typeof value === "object") {
    const entries = Object.entries(value as Record<string, unknown>)
      .filter(([, entry]) => entry !== undefined)
      .sort(([left], [right]) => (left < right ? -1 : left > right ? 1 : 0));
    return `{${entries.map(([key, entry]) => `${JSON.stringify(key)}:${stableJson(entry)}`).join(",")}}`;
  }
  return JSON.stringify(value) ?? "null";
}

/**
 * The deploy token of the post-deploy render: `fp-` and a content hash of everything that decides what the render writes. CloudFormation runs the custom
 * resource only when a property changes, so a deploy that changes none of these inputs does not render again, and one that changes any of them does.
 *
 * What it covers, and why (the render is `deploy_render` in `src/papyrus_content/projection/deploy_render.py`; it reads the published content, which is data
 * and renders itself as it changes, and everything below):
 * - the code: handler, `papyrus_content` (projector, Markus renderer, URL map, migrations the render runs first), `papyrus_knowledge_query`, requirements;
 * - the site files bundled into the function: the site projector and the static directory, where the design and theme live;
 * - the publication settings and the render environment (public origin, site environment, output prefix), which set URLs, canonicals and cache headers;
 * - the enabled plugins and their settings;
 * - this module's version, to force a render.
 * The code part is the render's own (`amplify/functions/shared/render-code-hash.mjs`, reading the source with `render_code_hash.py`): the definitions (functions, classes,
 * methods, constants) of the handler and of the modules that the render's entry points can name, so a change to a function the render never calls (a command, an
 * agent, a message only the command line prints) does not render, not even when it sits in a module the render loads. It errs toward too much where a name cannot be
 * resolved without running the code (an attribute of an unknown object brings in every method of that name), and `render_code_closure_test.py` traces a real render
 * and fails when it runs a function the hash leaves out.
 */
export function renderFingerprint(inputs: RenderFingerprintInputs): string {
  const parts: Record<string, string> = {
    version: String(RENDER_FINGERPRINT_VERSION),
    code: inputs.code,
    siteFiles: inputs.sharedTier ? "shared" : siteFilesContentHash(inputs.siteFiles),
    publication: stableJson(inputs.publication ?? null),
    plugins: stableJson(inputs.plugins ?? null),
    environment: stableJson(Object.fromEntries(RENDER_ENVIRONMENT_VARIABLES.map((name) => [name, (inputs.environment[name] ?? "").trim()]))),
  };
  const hash = createHash("sha256");
  for (const name of Object.keys(parts).sort()) hash.update(`${name}\0${parts[name]}\0`);
  return `fp-${hash.digest("hex").slice(0, 20)}`;
}

/** The fingerprint of the content-actions bundle a site backend builds. */
export function contentActionsCodeFingerprint(requirements: string[]): string {
  return bundleCodeFingerprint({ ...CONTENT_ACTIONS_BUNDLE, modules: [...CONTENT_ACTIONS_BUNDLE.modules], requirements });
}
