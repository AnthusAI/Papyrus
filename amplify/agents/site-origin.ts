import type { Function as LambdaFunction } from "aws-cdk-lib/aws-lambda";
import { bundledEnvironmentFile } from "../functions/shared/bundled-environment";
import type { SiteBundleFile } from "../functions/shared/python-bundle";
import { siteUrlsEnvironment } from "../publication/site-urls";

/**
 * The site's public address on a function that starts agent runs.
 *
 * The deploy knows it already: the app-shell template sets `PAPYRUS_SITE_ORIGIN` on the site's CMS branch from `cms.siteOrigin` or `cms.domainName`
 * (infra/amplify-app-shell/README.md). Every function that puts a wake on the site's queue (the Item feed, the change feed, Run now) passes it on as the wake's `siteOrigin`;
 * the procedure runner gives it to the run as `SITE_ORIGIN`, which is what a procedure that links to a Story reads (the announce agent, the newsletter assembler).
 * The build's schedule step reads the same variable (`papyrus_content.site_origin`). Nothing is typed in twice, and nothing falls back to another address.
 */
export const SITE_ORIGIN_ENV = "PAPYRUS_SITE_ORIGIN";

/** Names the site's public origin on a function, when the deploy has one. Adds no resource and no permission. */
export function setSiteOrigin(target: Pick<LambdaFunction, "addEnvironment">, environment: NodeJS.ProcessEnv = process.env): void {
  const origin = (environment[SITE_ORIGIN_ENV] ?? "").trim();
  if (origin) target.addEnvironment(SITE_ORIGIN_ENV, origin);
}

/**
 * The site's URL settings as a bundle file (`papyrus_environment.json`: `SITE_URLS_JSON`), for a function that puts wakes on the queue. They go in the bundle, never the environment (Lambda caps
 * that at 4 KB; `bundled-environment.ts`). The function puts them on each wake as `siteUrls` beside `siteOrigin`, and the runner gives them to the run as `SITE_URLS_JSON`
 * (`papyrus_content.site_origin.urls_from_environment`, `procedure_runner.child_environment`), so a run names a new Story's page before the page is in the sitemap. Nothing when the site has none.
 */
export function siteUrlsFile(urls: Record<string, unknown> | undefined): SiteBundleFile[] | undefined {
  const file = bundledEnvironmentFile(siteUrlsEnvironment(urls));
  return file === undefined ? undefined : [file];
}
