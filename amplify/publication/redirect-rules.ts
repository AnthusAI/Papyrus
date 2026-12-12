import { existsSync, readFileSync } from "node:fs";
import { resolve } from "node:path";

/** One pattern redirect as the edge function reads it: regex, target with $1..$9, status, excluded paths. */
export type EdgeRedirectRule = { p: string; t: string; s: number; x: string[] };

/** Mirrors DIRECTORY_HTML_PATTERN and DIRECTORY_SLASH_PATTERN in standard/config.py. */
const DIRECTORY_HTML_PATTERN = "^/(?!(?:.*/)?index\\.html$)(.+)\\.html$";
const DIRECTORY_SLASH_PATTERN = "^/((?:[^/]+/)*[^/.]+)$";

const START_MARKER = "/*PAPYRUS_PATTERN_RULES*/";
const END_MARKER = "/*END_PAPYRUS_PATTERN_RULES*/";

type ProjectionRedirects = { patterns?: { pattern: string; to: string; status?: number; except?: string[] }[] };
type ProjectionSettings = { site?: unknown; urls?: { style?: string; storyAddress?: string; draftPreviews?: boolean }; redirects?: ProjectionRedirects; agents?: { markdown?: boolean } };

/**
 * The pattern rules a site declares in projection.json: its `redirects.patterns`, plus, for
 * `urls.style: "directory"`, `/x.html` to `/x/`. Mirrors `StandardSettings.edge_rules` in Python.
 */
export function edgeRulesFromSettings(settings: ProjectionSettings): EdgeRedirectRule[] {
  const rules = (settings.redirects?.patterns ?? []).map((rule) => ({
    p: rule.pattern,
    t: rule.to,
    s: rule.status ?? 301,
    x: rule.except ?? [],
  }));
  if (settings.urls?.style === "directory") {
    // /x.html to /x/ (a directory index file such as /x/index.html is served as it is), then /x to /x/.
    rules.push({ p: DIRECTORY_HTML_PATTERN, t: "/$1/", s: 301, x: ["/404.html"] });
    rules.push({ p: DIRECTORY_SLASH_PATTERN, t: "/$1/", s: 301, x: ["/404"] });
  }
  return rules;
}

/** A standard-front-end site publishes Markdown twins unless it turns `agents.markdown` off. */
export function negotiatesMarkdown(settings: ProjectionSettings): boolean {
  return settings.site !== undefined && settings.agents?.markdown !== false;
}

/** A directory-style site keeps a page's Markdown twin at `/x/index.md`; the edge then serves a bare `/x.md` from there. */
export function usesDirectoryTwins(settings: ProjectionSettings): boolean {
  return negotiatesMarkdown(settings) && settings.urls?.style === "directory";
}

/**
 * `urls.storyAddress: "id"` serves a Story at `/<type base>/<id>/<slug>/` from its page at `/<type base>/<id>/`: the id selects the Story and the slug
 * is decorative. Off by default, so every other site routes exactly as before. Any value other than "slug" (the default) or "id" is refused, as in
 * `projection/standard/config.py`.
 */
export function usesStoryIdAddress(settings: ProjectionSettings): boolean {
  const address = settings.urls?.storyAddress;
  if (address === undefined || address === "slug") return false;
  if (address === "id") return true;
  throw new Error(`urls.storyAddress must be "slug" or "id", not ${JSON.stringify(address)}`);
}

/**
 * Whether the site serves an unpublished Story at its own id address as a draft preview (`urls.draftPreviews`, on by default on an id site; Ryan, 2026-12-11;
 * docs/story-public-ids.md, "Draft previews"). The edge needs nothing for it (the id route serves any id address); the backend uses it to let the Item change
 * feed ask content-actions for a draft page when a Story changes. As in `projection/standard/config.py`, a value other than true or false is refused.
 */
export function usesDraftPreviews(settings: ProjectionSettings): boolean {
  const value = settings.urls?.draftPreviews;
  if (value !== undefined && typeof value !== "boolean") throw new Error(`urls.draftPreviews must be true or false, not ${JSON.stringify(value)}`);
  return usesStoryIdAddress(settings) && value !== false;
}

/** Whether the site at `staticDir` serves draft previews (`usesDraftPreviews`); false when it has no projection.json. */
export function readDraftPreviews(staticDir: string | undefined, baseDirectory: string = process.cwd()): boolean {
  if (staticDir === undefined) return false;
  const settingsPath = resolve(baseDirectory, staticDir, "projection.json");
  if (!existsSync(settingsPath)) return false;
  return usesDraftPreviews(JSON.parse(readFileSync(settingsPath, "utf8")) as ProjectionSettings);
}

export type EdgeConfig = { rules: EdgeRedirectRule[]; negotiateMarkdown: boolean; directoryTwins: boolean; storyAddressId: boolean };

export function readEdgeConfig(staticDir: string | undefined, baseDirectory: string = process.cwd()): EdgeConfig {
  if (staticDir === undefined) return { rules: [], negotiateMarkdown: false, directoryTwins: false, storyAddressId: false };
  const settingsPath = resolve(baseDirectory, staticDir, "projection.json");
  if (!existsSync(settingsPath)) return { rules: [], negotiateMarkdown: false, directoryTwins: false, storyAddressId: false };
  const settings = JSON.parse(readFileSync(settingsPath, "utf8")) as ProjectionSettings;
  return { rules: edgeRulesFromSettings(settings), negotiateMarkdown: negotiatesMarkdown(settings), directoryTwins: usesDirectoryTwins(settings), storyAddressId: usesStoryIdAddress(settings) };
}

export function readEdgeRules(staticDir: string | undefined, baseDirectory: string = process.cwd()): EdgeRedirectRule[] {
  return readEdgeConfig(staticDir, baseDirectory).rules;
}

const NEGOTIATE_START = "/*PAPYRUS_NEGOTIATE_MARKDOWN*/";
const NEGOTIATE_END = "/*END_PAPYRUS_NEGOTIATE_MARKDOWN*/";
const TWINS_START = "/*PAPYRUS_DIRECTORY_TWINS*/";
const TWINS_END = "/*END_PAPYRUS_DIRECTORY_TWINS*/";
const WWW_START = "/*PAPYRUS_WWW_REDIRECT*/";
const WWW_END = "/*END_PAPYRUS_WWW_REDIRECT*/";
const ID_START = "/*PAPYRUS_STORY_ADDRESS_ID*/";
const ID_END = "/*END_PAPYRUS_STORY_ADDRESS_ID*/";

function spliceFlag(source: string, start: string, end: string, label: string): string {
  const from = source.indexOf(start);
  const to = source.indexOf(end);
  if (from === -1 || to === -1 || to < from) {
    throw new Error(`redirect function source has no ${label} markers`);
  }
  return source.slice(0, from + start.length) + "true" + source.slice(to);
}

/** The CloudFront Function source with the site's pattern rules and Markdown negotiation flag spliced in. */
export function compileRedirectFunctionSource(
  source: string,
  rules: EdgeRedirectRule[],
  options: { negotiateMarkdown?: boolean; directoryTwins?: boolean; wwwRedirect?: boolean; storyAddressId?: boolean } = {},
): string {
  const start = source.indexOf(START_MARKER);
  const end = source.indexOf(END_MARKER);
  if (start === -1 || end === -1 || end < start) {
    throw new Error("redirect function source has no pattern-rule markers");
  }
  let compiled = rules.length === 0 ? source : source.slice(0, start + START_MARKER.length) + JSON.stringify(rules) + source.slice(end);
  if (options.negotiateMarkdown === true) {
    compiled = spliceFlag(compiled, NEGOTIATE_START, NEGOTIATE_END, "markdown negotiation");
  }
  if (options.directoryTwins === true) {
    compiled = spliceFlag(compiled, TWINS_START, TWINS_END, "directory twin");
  }
  if (options.wwwRedirect === true) {
    compiled = spliceFlag(compiled, WWW_START, WWW_END, "www redirect");
  }
  if (options.storyAddressId === true) {
    compiled = spliceFlag(compiled, ID_START, ID_END, "story address by id");
  }
  return compiled;
}

/** The function is limited to 10 KB: whole-line comments are for readers of the source, not for the edge. */
export function stripFunctionComments(source: string): string {
  return source.replace(/^[ \t]*\/\/.*\n/gm, "");
}
