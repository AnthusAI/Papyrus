import { COMPUTE_ROLE_ARN_ENVIRONMENT_VARIABLE, environmentOrConfigured } from "../../deploy-identifiers";
import { readSiteUrls } from "../../publication/site-urls";
import type { PluginRequest, PluginResolveOptions } from "../types";

export const NEWSLETTER_SITE_ID = /^[a-z0-9][a-z0-9-]{0,39}$/;
export const NEWSLETTER_LIST_ID = /^[a-z][a-z0-9-]{0,39}$/;
export const COMPUTE_ROLE_ARN = /^arn:aws:iam::[0-9]{12}:role\/[A-Za-z0-9+=,.@_/-]{1,512}$/;
export const HOSTNAME = /^(?=.{1,253}$)[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$/;
export const LOCAL_PART = /^[a-z0-9!#$%&'*+/=?^_`{|}~-]+(?:\.[a-z0-9!#$%&'*+/=?^_`{|}~-]+)*$/;
export const SES_NAME = /^[A-Za-z0-9_-]{1,64}$/;
const ISSUE_TYPE = /^[a-z][a-z0-9_]{0,59}$/;
/** One path segment: it is the Item section of the archive and the `urls.sections` key of the site's projection.json. */
const ARCHIVE_PATH = /^\/[a-z0-9][a-z0-9_-]*\/$/;
const SCHEDULER_CRON = /^cron\(\S+ \S+ \S+ \S+ \S+ \S+\)$/;
const UNSAFE_CSS = /[<>{};"\\`]|url\(|expression\(|@import/i;
const CONTROL_CHARACTERS = /[\u0000-\u001f\u007f]/;

export const ITEM_URL_STYLES = ["html", "directory", "clean"] as const;
export type ItemUrlStyle = (typeof ITEM_URL_STYLES)[number];

export type NewsletterTheme = {
  accent: string;
  text: string;
  background: string;
  surface?: string;
  muted?: string;
  fontFamily?: string;
  logoUrl?: string;
  /** Branding, all optional: a plain theme keeps the plain layout. Colours are CSS values; the border is 1.5px when set. */
  headerBand?: string;
  headerText?: string;
  buttonFill?: string;
  buttonText?: string;
  buttonBorder?: string;
  footerBand?: string;
  footerText?: string;
  /** An absolute https image, drawn with alt text and explicit pixel size (web fonts do not load in email). */
  wordmarkImageUrl?: string;
  wordmarkAlt?: string;
  wordmarkWidth?: number;
  wordmarkHeight?: number;
  /** Draws the footer's wordmark at this width in pixels (1 to 400), smaller than the header's; the height keeps the aspect ratio. */
  footerWordmarkWidth?: number;
  labelFont?: string;
};

const THEME_STYLE_KEYS = [
  "surface", "muted", "fontFamily", "headerBand", "headerText", "buttonFill", "buttonText", "buttonBorder", "footerBand",
  "footerText", "labelFont",
] as const;
const THEME_KEYS = [
  "accent", "text", "background", ...THEME_STYLE_KEYS, "logoUrl", "wordmarkImageUrl", "wordmarkAlt", "wordmarkWidth", "wordmarkHeight",
  "footerWordmarkWidth",
];

export type NewsletterRule = { sections?: string[]; tags?: string[]; types?: string[] };

type ListBase = { id: string; name: string; description: string };
export type RoundupList = ListBase & {
  kind: "roundup";
  /** EventBridge Scheduler cron for assembling the draft, and the IANA time zone it runs in. */
  schedule: { draft: string; timezone: string };
  /** The CMS item type of an issue. */
  issueType: string;
  /** The Story types the roundup carries, such as `["article"]`. There is no default of every type: wiki pages and other kinds never qualify unless named. */
  types: string[];
  /** Where the sent issue is archived, such as `/roundup/`: one path segment, also the section the issue Items are filed under. */
  archivePath: string;
};
export type AlertList = ListBase & {
  kind: "alert";
  /** Which published items raise an alert. Absent or empty: every published item (an admin still approves it). */
  rule: NewsletterRule;
  approval: "admin" | "none";
};
export type NewsletterList = RoundupList | AlertList;

export type NewsletterConfig = {
  /** The site id: names the key parameter, the configuration set and the event topic. Must match the sending stack's SiteId. */
  siteId: string;
  /** The site's public https origin. The plugin's pages are at `<siteOrigin><basePath>/newsletter/...`. */
  siteOrigin: string;
  /** The site's `urls.basePath` from projection.json, as a path without slashes at either end ("" for a site at the root, "posts" for dataparade.io/posts). */
  basePath: string;
  /** The IAM role of the CMS app's server runtime (the `CmsComputeRoleArn` output of the app-shell stack): the only caller of the function. */
  computeRoleArn: string;
  sendingDomain: string;
  fromAddress: string;
  fromName: string;
  /** A site must set this to true before any list may send without approval. */
  theme: NewsletterTheme;
  lists: NewsletterList[];
  /** How the site addresses its item pages (`urls.style` in projection.json): roundup drafts link to published items with it. */
  itemUrlStyle: ItemUrlStyle;
  /** The `urls` settings of the site's projection.json, when it has one: a roundup draft names each Story's page from them (`SITE_URLS_JSON`, PPY-8086a8). */
  siteUrls?: Record<string, unknown>;
  /** The site's quality floor (`quality.floorStars` in projection.json, 1 to 5): a roundup draft takes only Stories rated at least this. Absent: no floor. Keep it equal to the site's. */
  floorStars?: number;
  /** `papyrus-<siteId>` unless overridden. */
  configurationSet: string;
  /** `papyrus-newsletter-events-<siteId>` unless overridden. */
  eventTopicName: string;
};

const KNOWN_KEYS = new Set([
  "name", "siteId", "siteOrigin", "basePath", "computeRoleArn", "sendingDomain", "fromAddress", "fromName", "theme", "lists",
  "configurationSet", "eventTopicName", "itemUrlStyle", "floorStars",
]);
const LIST_KEYS = {
  roundup: ["id", "name", "description", "kind", "schedule", "issueType", "types", "archivePath"],
  alert: ["id", "name", "description", "kind", "rule", "approval"],
};

function fail(message: string): never {
  throw new Error(`newsletter plugin ${message}`);
}

export function record(raw: unknown, label: string, known: string[]): Record<string, unknown> {
  if (typeof raw !== "object" || raw === null || Array.isArray(raw)) fail(`${label} must be an object`);
  const unknown = Object.keys(raw).filter((key) => !known.includes(key));
  if (unknown.length > 0) fail(`${label} has unknown settings: ${unknown.join(", ")}`);
  return raw as Record<string, unknown>;
}

export function text(raw: unknown, label: string, maximum: number, options: { optional?: boolean; fallback?: string } = {}): string {
  const value = raw === undefined ? options.fallback : raw;
  if (value === undefined) fail(`${label} is required`);
  if (typeof value !== "string" || CONTROL_CHARACTERS.test(value) || value.trim() !== value) {
    fail(`${label} must be text on one line with no leading or trailing spaces`);
  }
  if (value.length === 0 && !options.optional) fail(`${label} is required`);
  if (value.length > maximum) fail(`${label} must be at most ${maximum} characters`);
  return value;
}

export function matching(raw: unknown, label: string, pattern: RegExp, description: string, fallback?: string): string {
  const value = raw === undefined ? fallback : raw;
  if (typeof value !== "string" || !pattern.test(value)) fail(`${label} must be ${description}`);
  return value;
}

function timeZone(raw: unknown, label: string): string {
  const value = text(raw, label, 64);
  try {
    new Intl.DateTimeFormat("en-US", { timeZone: value });
  } catch {
    fail(`${label} must be an IANA time zone such as America/New_York`);
  }
  return value;
}

export function origin(raw: unknown): string {
  const value = text(raw, "siteOrigin", 200);
  let parsed: URL | undefined;
  try {
    parsed = new URL(value);
  } catch {
    parsed = undefined;
  }
  if (!parsed || parsed.protocol !== "https:" || parsed.origin !== value) fail("siteOrigin must be an https origin such as https://example.com with no path");
  return value;
}

/** `urls.basePath` as projection.json writes it ("/posts" or "posts"): lowercase path segments, no dots, at most 3 deep. */
const BASE_PATH = /^[a-z0-9][a-z0-9_-]*(\/[a-z0-9][a-z0-9_-]*){0,2}$/;

export function basePath(raw: unknown): string {
  if (raw === undefined) return "";
  const value = typeof raw === "string" ? raw.replace(/^\/+|\/+$/g, "") : null;
  if (value === null || (value !== "" && !BASE_PATH.test(value))) fail('basePath must be the site\'s urls.basePath, a lowercase path such as "/posts"');
  return value;
}

function stringList(raw: unknown, label: string): string[] | undefined {
  if (raw === undefined) return undefined;
  if (!Array.isArray(raw) || raw.length === 0 || raw.length > 50) fail(`${label} must be a list of 1 to 50 names`);
  return [...new Set(raw.map((entry, index) => text(entry, `${label}[${index}]`, 80)))];
}

export function floorStars(raw: unknown): number | undefined {
  if (raw === undefined) return undefined;
  if (typeof raw !== "number" || !Number.isInteger(raw) || raw < 1 || raw > 5) fail("floorStars must be a whole number from 1 to 5");
  return raw;
}

export function itemUrlStyle(raw: unknown): ItemUrlStyle {
  if (raw === undefined) return "html";
  if (typeof raw !== "string" || !(ITEM_URL_STYLES as readonly string[]).includes(raw)) fail(`itemUrlStyle must be one of ${ITEM_URL_STYLES.join(", ")}`);
  return raw as ItemUrlStyle;
}

export function resolveTheme(raw: unknown): NewsletterTheme {
  const theme = record(raw, "theme", THEME_KEYS);
  const resolved: NewsletterTheme = {
    accent: text(theme.accent, "theme.accent", 80),
    text: text(theme.text, "theme.text", 80),
    background: text(theme.background, "theme.background", 80),
  };
  for (const key of THEME_STYLE_KEYS) {
    if (theme[key] !== undefined) resolved[key] = text(theme[key], `theme.${key}`, 200);
  }
  for (const [key, value] of Object.entries(resolved)) {
    if (typeof value === "string" && UNSAFE_CSS.test(value)) fail(`theme.${key} contains characters that are not allowed in a style value`);
  }
  if (theme.logoUrl !== undefined) {
    const logoUrl = text(theme.logoUrl, "theme.logoUrl", 500);
    if (!/^https:\/\//.test(logoUrl)) fail("theme.logoUrl must be an https URL");
    resolved.logoUrl = logoUrl;
  }
  if (theme.wordmarkImageUrl !== undefined) {
    const url = text(theme.wordmarkImageUrl, "theme.wordmarkImageUrl", 500);
    if (!/^https:\/\/[^\s"'<>\\`]+$/.test(url)) fail("theme.wordmarkImageUrl must be an absolute https URL");
    resolved.wordmarkImageUrl = url;
    for (const key of ["wordmarkWidth", "wordmarkHeight"] as const) {
      const value = theme[key];
      if (typeof value !== "number" || !Number.isInteger(value) || value < 1 || value > 2000) {
        fail(`theme.${key} is required with theme.wordmarkImageUrl and must be a whole number of pixels from 1 to 2000`);
      }
      resolved[key] = value;
    }
  } else if (theme.wordmarkWidth !== undefined || theme.wordmarkHeight !== undefined) {
    fail("theme.wordmarkWidth and theme.wordmarkHeight need theme.wordmarkImageUrl");
  }
  if (theme.footerWordmarkWidth !== undefined) {
    if (theme.wordmarkImageUrl === undefined) fail("theme.footerWordmarkWidth needs theme.wordmarkImageUrl");
    const width = theme.footerWordmarkWidth;
    if (typeof width !== "number" || !Number.isInteger(width) || width < 1 || width > 400) {
      fail("theme.footerWordmarkWidth must be a whole number of pixels from 1 to 400");
    }
    resolved.footerWordmarkWidth = width;
  }
  if (theme.wordmarkAlt !== undefined) {
    const alt = text(theme.wordmarkAlt, "theme.wordmarkAlt", 200);
    if (/[\u0000-\u001f\u007f]/.test(alt)) fail("theme.wordmarkAlt must not contain control characters");
    resolved.wordmarkAlt = alt;
  }
  return resolved;
}

export function resolveRule(raw: unknown, label: string): NewsletterRule {
  if (raw === undefined) return {};
  const rule = record(raw, label, ["sections", "tags", "types"]);
  return {
    ...(rule.sections === undefined ? {} : { sections: stringList(rule.sections, `${label}.sections`) }),
    ...(rule.tags === undefined ? {} : { tags: stringList(rule.tags, `${label}.tags`) }),
    ...(rule.types === undefined ? {} : { types: stringList(rule.types, `${label}.types`) }),
  };
}

function resolveList(raw: unknown, index: number): NewsletterList {
  const label = `lists[${index}]`;
  if (typeof raw !== "object" || raw === null || Array.isArray(raw)) fail(`${label} must be an object`);
  const kind = (raw as Record<string, unknown>).kind;
  if (kind !== "roundup" && kind !== "alert") fail(`${label}.kind must be "roundup" or "alert"`);
  const list = record(raw, label, LIST_KEYS[kind]);
  const base = {
    id: matching(list.id, `${label}.id`, NEWSLETTER_LIST_ID, "lowercase letters, digits and hyphens, starting with a letter (at most 40 characters)"),
    name: text(list.name, `${label}.name`, 80),
    description: text(list.description, `${label}.description`, 300, { optional: true, fallback: "" }),
  };
  if (kind === "roundup") {
    const schedule = record(list.schedule, `${label}.schedule`, ["draft", "timezone"]);
    return {
      ...base,
      kind,
      schedule: {
        draft: matching(schedule.draft, `${label}.schedule.draft`, SCHEDULER_CRON, 'an EventBridge Scheduler cron such as "cron(0 13 ? * FRI *)"'),
        timezone: timeZone(schedule.timezone, `${label}.schedule.timezone`),
      },
      issueType: matching(list.issueType, `${label}.issueType`, ISSUE_TYPE, "the lowercase Item type the site gives its issues, such as post (a site-defined Story type, never a default of the engine)"),
      types: stringList(list.types, `${label}.types`) ?? fail(`${label}.types is required: the Story types the roundup carries, such as ["article"]`),
      archivePath: matching(list.archivePath, `${label}.archivePath`, ARCHIVE_PATH, 'a path that starts and ends with "/", such as /roundup/'),
    };
  }
  const approval = list.approval === undefined ? "admin" : list.approval;
  if (approval !== "admin" && approval !== "none") fail(`${label}.approval must be "admin" or "none"`);
  return { ...base, kind, rule: resolveRule(list.rule, `${label}.rule`), approval };
}

export function resolveNewsletterConfig(request: PluginRequest, options: PluginResolveOptions = {}): NewsletterConfig {
  const raw = record(typeof request === "string" ? { name: request } : request, "settings", [...KNOWN_KEYS]);
  const siteId = matching(raw.siteId, "siteId", NEWSLETTER_SITE_ID, "a lowercase site id (letters, digits, hyphens), the SiteId of the sending stack");
  const computeRoleArn = environmentOrConfigured(COMPUTE_ROLE_ARN_ENVIRONMENT_VARIABLE, raw.computeRoleArn);
  if (typeof computeRoleArn !== "string" || !COMPUTE_ROLE_ARN.test(computeRoleArn)) {
    fail(`computeRoleArn must be the IAM role ARN of the CMS app's compute role (the CmsComputeRoleArn output); set the ${COMPUTE_ROLE_ARN_ENVIRONMENT_VARIABLE} branch environment variable or the plugin's computeRoleArn`);
  }
  const sendingDomain = matching(raw.sendingDomain, "sendingDomain", HOSTNAME, "a lowercase domain name such as news.example.com");
  const fromAddress = text(raw.fromAddress, "fromAddress", 254);
  const [local, domain, ...extra] = fromAddress.split("@");
  if (extra.length > 0 || !local || local.length > 64 || !LOCAL_PART.test(local) || domain !== sendingDomain) {
    fail(`fromAddress must be an address on ${sendingDomain} (lowercase, such as newsletter@${sendingDomain})`);
  }
  if (!Array.isArray(raw.lists) || raw.lists.length === 0 || raw.lists.length > 20) fail("lists must be a list of 1 to 20 lists");
  const lists = raw.lists.map((entry, index) => resolveList(entry, index));
  const duplicates = lists.map((list) => list.id).filter((id, index, ids) => ids.indexOf(id) !== index);
  if (duplicates.length > 0) fail(`lists has duplicate ids: ${[...new Set(duplicates)].join(", ")}`);
  const roundups = lists.filter((list) => list.kind === "roundup");
  if (new Set(roundups.map((list) => (list as RoundupList).archivePath)).size !== roundups.length) fail("roundup lists need different archivePath values");
  return {
    siteId,
    siteOrigin: origin(raw.siteOrigin),
    basePath: basePath(raw.basePath),
    computeRoleArn,
    sendingDomain,
    fromAddress,
    fromName: text(raw.fromName, "fromName", 80),
    theme: resolveTheme(raw.theme),
    lists,
    itemUrlStyle: itemUrlStyle(raw.itemUrlStyle),
    ...(() => { const siteUrls = readSiteUrls(options.staticDir, options.baseDirectory); return siteUrls === undefined ? {} : { siteUrls }; })(),
    ...(raw.floorStars === undefined ? {} : { floorStars: floorStars(raw.floorStars) }),
    configurationSet: matching(raw.configurationSet, "configurationSet", SES_NAME, "an SES configuration set name", `papyrus-${siteId}`),
    eventTopicName: matching(raw.eventTopicName, "eventTopicName", SES_NAME, "an SNS topic name", `papyrus-newsletter-events-${siteId}`),
  };
}
