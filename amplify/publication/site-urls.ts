/**
 * The `urls` settings of a site's projection.json, handed to the functions that link to a Story without a projector (PPY-8086a8).
 *
 * The projector names a Story's page from these settings (style, base path, the URL group of its section or type, `storyAddress`). The announce agent (the
 * notifications function) and the announcement door (the image service) read them as `SITE_URLS_JSON` and work the address out with the projector's own code
 * (`papyrus_content.story_address`), so a drafted link is the page's address and never one rebuilt from the section and the slug. Pure: no CDK imports.
 */
import { existsSync, readFileSync } from "node:fs";
import { resolve } from "node:path";

export const SITE_URLS_ENV = "SITE_URLS_JSON";

/** The `urls` object of `<staticDir>/projection.json`, or `undefined` when the site has no static directory or no projection.json. */
export function readSiteUrls(staticDir: string | undefined, baseDirectory: string = process.cwd()): Record<string, unknown> | undefined {
  if (staticDir === undefined) return undefined;
  const settingsPath = resolve(baseDirectory, staticDir, "projection.json");
  if (!existsSync(settingsPath)) return undefined;
  const settings = JSON.parse(readFileSync(settingsPath, "utf8")) as { urls?: unknown };
  const urls = settings.urls ?? {};
  if (typeof urls !== "object" || urls === null || Array.isArray(urls)) throw new Error(`urls in ${settingsPath} must be an object`);
  return urls as Record<string, unknown>;
}

/** `{ SITE_URLS_JSON }` for a function's environment, or nothing when the site has no URL settings to hand over. */
export function siteUrlsEnvironment(urls: Record<string, unknown> | undefined): Record<string, string> {
  return urls === undefined ? {} : { [SITE_URLS_ENV]: JSON.stringify(urls) };
}

/**
 * The origin the site names as its production address: `site.productionUrl` in `<staticDir>/projection.json`, without a trailing slash, or `undefined` when the
 * site has no static directory, no projection.json or no productionUrl. A site behind the shared edge has no distribution of its own to name its public host, so
 * this is the host its backend hands to the functions as `PAPYRUS_SITE_PUBLIC_URL` (PPY-47f808): the projection already resolves its own origin to this value
 * when the variable is unset (`projection/standard/environment.py`), so the variable states what the render already assumes.
 */
export function readSiteProductionUrl(staticDir: string | undefined, baseDirectory: string = process.cwd()): string | undefined {
  if (staticDir === undefined) return undefined;
  const settingsPath = resolve(baseDirectory, staticDir, "projection.json");
  if (!existsSync(settingsPath)) return undefined;
  const settings = JSON.parse(readFileSync(settingsPath, "utf8")) as { site?: { productionUrl?: unknown } };
  const value = settings.site?.productionUrl;
  if (value === undefined || value === null || value === "") return undefined;
  if (typeof value !== "string") throw new Error(`site.productionUrl in ${settingsPath} must be a string`);
  return value.trim().replace(/\/+$/, "") || undefined;
}
