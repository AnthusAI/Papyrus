import type { SiteBundleFile } from "./python-bundle";

/**
 * Large structured configuration a function reads as environment variables, delivered in its bundle instead (PPY-8086a8 follow-up).
 *
 * Lambda refuses a function whose environment is over 4 KB in all, and a site's `urls` block, a newsletter's lists and its theme are each of any size
 * (Shipped on Papyrus 6.18.0: SITE_URLS_JSON 1,050 bytes, LISTS_JSON 893 and THEME_JSON 553 took the newsletter function to 3,629). The backend writes
 * those variables, with the same names and the same text, into `papyrus_environment.json` at the bundle root; the function's entry module loads them
 * into its process environment before it reads any (`papyrus_content/bundled_settings.py`, `load_bundled_environment`). Code reads them as before.
 */
export const BUNDLED_ENVIRONMENT_FILE = "papyrus_environment.json";

/** The bundle file holding `variables`, or undefined when there are none. */
export function bundledEnvironmentFile(variables: Record<string, string>): SiteBundleFile | undefined {
  if (Object.keys(variables).length === 0) return undefined;
  return { content: `${JSON.stringify(variables, null, 2)}\n`, to: BUNDLED_ENVIRONMENT_FILE };
}
