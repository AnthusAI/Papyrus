/** Types and plain-words helpers for Administration > Announcements. Presentation and validation hints only: the function enforces every rule. */

export type AnnouncementMode = "off" | "dry_run" | "on";
export type PauseReason = "budget" | "disconnected" | "manual";

export type OpportunitySettings = {
  enabled: boolean;
  budget: string | null;
  postPrice: string | null;
  userPrice: string | null;
};

export type StoryTypeChoice = "article" | "post";

/** One announcement rule. A Story is announced when ANY rule of the list matches. `effectiveFrom` is stamped by the function and read-only here. */
export type AnnouncementRule = {
  storyTypes: StoryTypeChoice[];
  /** Empty means every section. */
  sections: string[];
  minStars: number;
  effectiveFrom?: string | null;
};

/** The pause. After it is lifted the record keeps the pause that was lifted and who resumed it, when and why, so the page (and `papyrus announcements settings show`) can still say. */
export type PauseState = {
  paused: boolean; reason: PauseReason | null; detail: string | null; by: string | null; at: string | null;
  lastPause?: { reason: PauseReason | null; detail: string | null; by: string | null; at: string | null } | null;
  lastResume?: { by: string; at: string; detail?: string | null } | null;
};

export type AnnouncementSettings = {
  mode: AnnouncementMode;
  pause: PauseState;
  /** Ordered; may be empty (nothing is announced while it is). Rules are numbered from 1 in this order. */
  rules: AnnouncementRule[];
  /** Fail closed unless an automated single-Story announcement has a validated native X cover. */
  requireNativeImage?: boolean;
  budget: number | null;
  billingCycleDay?: number | null;
  opportunities?: OpportunitySettings;
  prices: { createPost: number; createPostWithUrl: number; deletePost: number; readPost: number; mediaUpload?: number | null; asOf: string };
  labelConfirmed: boolean;
  /** How long a Delivery stays a draft that people edit, and how long before its release it locks (src/papyrus_content/announcements/edit_windows.py). */
  editWindows?: EditWindow[];
};

/** One entry of the settings' `editWindows`: `kind` and `channel` are each optional, and the narrowest entry that fits wins. */
export type EditWindow = { kind?: string; channel?: string; windowMinutes: number; lockLeadMinutes?: number };

export type XStatus = {
  clientId: string | null;
  secretSaved: boolean;
  secretSavedAt: string | null;
  connection: "not_connected" | "connected" | "needs_reconnecting";
  handle: string | null;
  accountId: string | null;
  scopes: string[];
  connectedAt: string | null;
  lastRefreshAt: string | null;
  refreshHealth: { healthy: boolean; error: string | null };
  /** What the Caducus that sends (the backend's) can do, reported by the backend; absent from a backend that predates it. */
  capabilities?: { articleThreads?: boolean; nativeImageUpload?: boolean };
};

export type XUsage = { postsThisCycle: string | null; postCap: string | null; capResetDay: number | null };

export type AnnouncementFailure = { ok: false; error: string; message?: string; runId?: string };

/** The three-star decision (PPY-0e8d66): nothing below it is public or announced. The function holds the same number. */
export const QUALITY_FLOOR_STARS = 3;
export const STAR_CHOICES = [3, 4, 5] as const;

export const MODE_OPTIONS: { value: AnnouncementMode; label: string; detail: string }[] = [
  { value: "off", label: "Off", detail: "Nothing is built or posted." },
  { value: "dry_run", label: "Dry run", detail: "Each post is built exactly, shown here, and never sent. Nothing is spent." },
  { value: "on", label: "On", detail: "Posts are sent to X as soon as a Story qualifies." },
];

export const STORY_TYPE_OPTIONS: { value: "article" | "post"; label: string }[] = [
  { value: "article", label: "Articles" },
  { value: "post", label: "Posts" },
];

/** The rule a new row starts as. */
export function newRule(): AnnouncementRule {
  return { storyTypes: ["article"], sections: [], minStars: 5 };
}

const starsWords = (stars: number) => `${stars} stars`;

/** A rule in plain words: "Posts, 4 stars or more" / "Articles and Posts in Security, 5 stars". `sectionTitle` turns a section id into its title. */
export function ruleWords(rule: AnnouncementRule, sectionTitle: (id: string) => string = (id) => id): string {
  const kinds = STORY_TYPE_OPTIONS.filter((option) => rule.storyTypes.includes(option.value)).map((option) => option.label);
  const types = kinds.length === 0 ? "No Story types" : kinds.join(" and ");
  const where = rule.sections.length ? ` in ${rule.sections.map(sectionTitle).join(", ")}` : "";
  return `${types}${where}, ${starsWords(rule.minStars)}${rule.minStars < 5 ? " or more" : ""}`;
}

const sameSet = (a: readonly string[], b: readonly string[]) => {
  const left = new Set(a), right = new Set(b);
  return left.size === right.size && [...left].every((value) => right.has(value));
};

/** The saved rule a proposed rule keeps its date from: same Story types, sections and bar (each as a set). Undefined means the function stamps it new when saved. */
export function matchingSavedRule(rule: AnnouncementRule, saved: readonly AnnouncementRule[]): AnnouncementRule | undefined {
  return saved.find((other) => other.minStars === rule.minStars && sameSet(other.storyTypes, rule.storyTypes) && sameSet(other.sections, rule.sections));
}

/** "In effect since 12 Nov 00:00 UTC", or "Takes effect when you save" for a rule that is new or changed since the last save. */
export function effectiveFromWords(rule: AnnouncementRule, saved: readonly AnnouncementRule[], earlier: readonly AnnouncementRule[] = []): string {
  // A copy of an earlier rule is a repeat the function refuses, so it never shows the original's date.
  const kept = matchingSavedRule(rule, earlier) ? undefined : matchingSavedRule(rule, saved);
  return kept?.effectiveFrom ? `In effect since ${formatWhen(kept.effectiveFrom)}` : "Takes effect when you save";
}

export const NO_BACKLOG_WORDS = "Only Stories published, or rated up to the bar, on or after this time are announced under a rule; nothing before it is announced as a backlog.";
export const ANY_RULE_WORDS = "A Story is announced when any rule matches. References never are. Unrated Stories and model predictions never qualify.";
export const RULES_NEEDED_WORDS = "Add at least one rule before choosing Dry run or On.";

/** The browser keeps the OAuth state here between leaving for X and coming back to the callback page. */
export const X_STATE_STORAGE_KEY = "papyrus.announcements.x.state";

export const X_PRICING_URL = "https://docs.x.com/x-api/getting-started/pricing";

export const SETUP_INTRO =
  "Papyrus posts on your publication's X account when a Story meets the bar you set. You need an X developer app (a paid X subscription, the blue check, does not include this) with prepaid credits; each announcement costs about $0.20.";

export function setupSteps(callbackUrl: string): { text: string; copy?: string }[] {
  return [
    { text: "On developer.x.com, sign in with your own account and create an app for this publication." },
    { text: "In the app's User authentication settings choose OAuth 2.0, App permissions \"Read and write\", and Type of app \"Web App, Automated App or Bot\". For the callback URL paste this address:", copy: callbackUrl },
    { text: "In X's billing page, buy credits and set a spending limit equal to the budget below." },
    { text: "Paste the app's Client ID and Client Secret below. The secret is stored encrypted and never shown again." },
    { text: "Choose Connect X account and sign in to X as the publication's own account." },
    { text: "Start in Dry run to see posts without sending them, then switch to On when they look right." },
  ];
}

export function callbackUrl(origin: string, newsroomBasePath: string): string {
  return `${origin.replace(/\/$/, "")}${newsroomBasePath.replace(/\/$/, "")}/settings/announcements/x/callback`;
}

/** The browser keeps the LinkedIn OAuth state here between leaving for LinkedIn and coming back to the callback page. */
export const LINKEDIN_STATE_STORAGE_KEY = "papyrus.announcements.linkedin.state";

export type LinkedInStatus = {
  clientId: string | null;
  secretSaved: boolean;
  secretSavedAt: string | null;
  authorType: "organization" | "person";
  authorId: string | null;
  authorUrn: string | null;
  connection: "not_connected" | "connected" | "needs_reconnecting";
  scopes: string[];
  connectedAt: string | null;
  accessExpiresAt: string | null;
  accessDaysLeft: number | null;
  refreshesItself: boolean;
  warning: string | null;
  refreshHealth: { healthy: boolean; error: string | null };
};

/** The address LinkedIn sends the owner back to; the same string goes to LinkedIn's app settings, to Begin and to Complete. */
export function linkedInCallbackUrl(origin: string, newsroomBasePath: string): string {
  return `${origin.replace(/\/$/, "")}${newsroomBasePath.replace(/\/$/, "")}/settings/announcements/linkedin/callback`;
}

export function linkedInSetupSteps(callback: string): { text: string; copy?: string }[] {
  return [
    { text: "On linkedin.com/developers create an app for this publication (it needs a LinkedIn Company Page to be tied to). Ask for the Community Management API product." },
    { text: "In the app's Auth tab, under Authorized redirect URLs for your app, add this address exactly:", copy: callback },
    { text: "Copy the app's Client ID and Client Secret into the boxes below. The secret is stored encrypted and never shown again." },
    { text: "Choose who posts: a Company Page (give the number in its admin address, linkedin.com/company/<number>/admin) or yourself as a member." },
    { text: "Choose Connect LinkedIn and approve as that page's administrator." },
  ];
}

export function linkedInConnectionWords(status: LinkedInStatus): string {
  if (status.connection === "connected") {
    const who = status.authorType === "organization" ? `Company Page ${status.authorId ?? ""}`.trim() : "your member account";
    const left = status.refreshesItself ? "" : status.accessDaysLeft !== null ? `; sign in again within ${status.accessDaysLeft} days` : "";
    return `Connected: posting as ${who}${left}`;
  }
  if (status.connection === "needs_reconnecting") return "LinkedIn needs you to sign in again.";
  return "Not connected";
}

export function formatMoney(amount: number): string {
  const decimals = Math.abs(amount * 100 - Math.round(amount * 100)) > 1e-9 ? 3 : 2;
  return `$${amount.toFixed(decimals)}`;
}

export function formatWhen(iso: string | null | undefined): string {
  if (!iso) return "never";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return `${date.getUTCDate()} ${date.toLocaleString("en-GB", { month: "short", timeZone: "UTC" })} ${String(date.getUTCHours()).padStart(2, "0")}:${String(date.getUTCMinutes()).padStart(2, "0")} UTC`;
}

export function formatDate(day: string): string {
  const date = new Date(`${day}T00:00:00Z`);
  if (Number.isNaN(date.getTime())) return day;
  return `${date.getUTCDate()} ${date.toLocaleString("en-GB", { month: "short", timeZone: "UTC" })} ${date.getUTCFullYear()}`;
}

/** The pause line shown at the top of the page: who, when and why, in words (never colour alone). */
export function pauseText(pause: AnnouncementSettings["pause"]): string {
  if (!pause.paused) return "Posts follow the mode below.";
  const why =
    pause.reason === "budget" ? "the budget for this X billing cycle was reached"
    : pause.reason === "disconnected" ? "the X account is not connected"
    : "paused by hand";
  const who = pause.by && pause.by !== "system" ? ` by ${pause.by}` : "";
  const when = pause.at ? `, ${formatWhen(pause.at)}` : "";
  return `Paused${who}${when}: ${why}.${pause.detail && pause.reason !== "manual" ? ` ${pause.detail}` : ""}`;
}

/** The last pause and the last resume, who and when and why, in words. Empty when announcements were never paused. Kept after a resume so it can be checked. */
export function pauseHistoryWords(pause: PauseState): { kind: "pause" | "resume"; text: string }[] {
  const lines: { kind: "pause" | "resume"; text: string }[] = [];
  const last = pause.paused ? { reason: pause.reason, detail: pause.detail, by: pause.by, at: pause.at } : pause.lastPause;
  if (last && !pause.paused) {
    const who = last.by && last.by !== "system" ? ` by ${last.by}` : last.by === "system" ? " by the system" : "";
    lines.push({ kind: "pause", text: `Last paused${who}, ${formatWhen(last.at)}${last.detail ? `: ${last.detail}` : ""}` });
  }
  if (pause.lastResume) {
    const { by, at, detail } = pause.lastResume;
    lines.push({ kind: "resume", text: `Last resumed${by === "system" ? " by the system" : ` by ${by}`}, ${formatWhen(at)}${detail ? `: ${detail}` : ""}` });
  }
  return lines;
}

export function connectionWords(status: XStatus): string {
  if (status.connection === "connected") return `Connected: @${status.handle}`;
  if (status.connection === "needs_reconnecting") return `Needs reconnecting${status.handle ? ` (@${status.handle})` : ""}`;
  return "No X account connected";
}

/** Why a mode cannot be chosen yet, in plain words. Empty means it can. The function checks the same rules. */
export function modeBlockers(mode: AnnouncementMode, settings: Pick<AnnouncementSettings, "budget" | "labelConfirmed">, status: XStatus): string[] {
  const reasons: string[] = [];
  if (mode !== "off" && status.connection !== "connected") reasons.push("Connect an X account first.");
  if (mode === "on" && !settings.labelConfirmed) reasons.push("Confirm that the account shows X's Automated label.");
  if (mode === "on" && !settings.budget) reasons.push("Enter a budget per X billing cycle.");
  return reasons;
}

export function failureText(failure: AnnouncementFailure): string {
  if (failure.message) return failure.message;
  if (failure.error === "forbidden") return "Your role cannot do this.";
  return "Announcements are not available on this site yet.";
}

/** The ratings the sort of the list keys to; the key of the saved section ids is stable even when a title changes. */
export function toggled<T>(list: readonly T[], value: T): T[] {
  return list.includes(value) ? list.filter((entry) => entry !== value) : [...list, value];
}

/** X renamed its media upload scope to `media`; `media.write` is the deprecated alias, and connections that hold it keep working. */
export const hasMediaPermission = (scopes: readonly string[] | undefined | null): boolean =>
  Boolean(scopes?.includes("media") || scopes?.includes("media.write"));
