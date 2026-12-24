import type { AnnouncementsApi } from "./announcements-client";
import { matchingSavedRule, type AnnouncementRule, type AnnouncementSettings, type LinkedInStatus, type XStatus } from "./announcements-model";

/** Demo data for `?demo=1` and the local preview only. Nothing here is read by a signed-in site. */
const DEMO_REDIRECT_HANDLE = "mom_test";

export function createFixtureApi(initial?: { connected?: boolean }): AnnouncementsApi {
  let settings: AnnouncementSettings = {
    mode: "off",
    pause: { paused: false, reason: null, detail: null, by: null, at: null },
    rules: [{ storyTypes: ["article"], sections: [], minStars: 5, effectiveFrom: "2026-11-12T00:00:00Z" }],
    budget: null,
    prices: { createPost: 0.015, createPostWithUrl: 0.2, deletePost: 0.01, readPost: 0.005, asOf: "2026-11-12" },
    labelConfirmed: false,
  };
  let status: XStatus = {
    clientId: null, secretSaved: false, secretSavedAt: null, connection: "not_connected", handle: null, accountId: null, scopes: [],
    connectedAt: null, lastRefreshAt: null, refreshHealth: { healthy: false, error: null },
  };
  if (initial?.connected) status = connectedStatus({ ...status, clientId: "demo-client-id", secretSaved: true, secretSavedAt: "2026-11-13T08:00:00Z" });
  let professional: LinkedInStatus = {
    clientId: null, secretSaved: false, secretSavedAt: null, authorType: "organization", authorId: null, authorUrn: null, connection: "not_connected", scopes: [],
    connectedAt: null, accessExpiresAt: null, accessDaysLeft: null, refreshesItself: false, warning: null, refreshHealth: { healthy: false, error: null },
  };
  const api = (async (operation: string, input: Record<string, unknown> = {}) => {
    switch (operation) {
      case "announcementsSettings": return { ok: true, settings };
      case "announcementsXStatus": return { ok: true, status };
      case "announcementsXUsage": return status.connection === "connected" ? { ok: true, usage: { postsThisCycle: "12", postCap: "2000", capResetDay: 9 } } : { ok: false, error: "not_connected", message: "No X account is connected." };
      case "announcementsXSaveApp":
        status = { ...status, clientId: String(input.clientId), secretSaved: true, secretSavedAt: "2026-11-13T08:00:00Z" };
        return { ok: true, status };
      case "announcementsXBegin": return { ok: true, authorizeUrl: "#demo-x-authorize", state: "demo" };
      case "announcementsXComplete": status = connectedStatus(status); return { ok: true, status };
      case "announcementsXDisconnect":
        status = { ...status, connection: "not_connected", handle: null, accountId: null, scopes: [], connectedAt: null, lastRefreshAt: null, refreshHealth: { healthy: false, error: null } };
        settings = { ...settings, pause: { paused: true, reason: "disconnected", detail: "The X account was disconnected.", by: "demo", at: new Date().toISOString() } };
        return { ok: true, status, settings };
      case "announcementsPause":
        {
          const now = new Date().toISOString();
          const reason = typeof input.reason === "string" && input.reason.trim() ? input.reason.trim() : null;
          const was = settings.pause;
          settings = { ...settings, pause: input.paused
            ? { paused: true, reason: "manual", detail: reason ?? "Paused by hand.", by: "demo", at: now, ...(was.lastResume ? { lastResume: was.lastResume } : {}) }
            : was.paused
              ? { paused: false, reason: null, detail: null, by: null, at: null, lastPause: { reason: was.reason, detail: was.detail, by: was.by, at: was.at }, lastResume: { by: "demo", at: now, detail: reason } }
              : was };
        }
        return { ok: true, settings };
      case "announcementsSaveSettings": {
        const proposed = input.settings as AnnouncementSettings;
        const checked = checkRules(proposed.rules, proposed.mode, settings.rules);
        if ("failure" in checked) return { ok: false, ...checked.failure };
        settings = { ...settings, ...proposed, rules: checked.rules, pause: settings.pause };
        return { ok: true, settings };
      }
      case "announcementsLinkedInStatus": return { ok: true, status: professional };
      case "announcementsLinkedInSaveApp":
        professional = { ...professional, clientId: String(input.clientId), secretSaved: true, secretSavedAt: "2026-12-24T08:00:00Z" };
        return { ok: true, status: professional };
      case "announcementsLinkedInSetAuthor":
        professional = { ...professional, authorType: input.authorType === "person" ? "person" : "organization", authorId: input.authorType === "person" ? null : String(input.authorId ?? "") };
        return { ok: true, status: professional };
      case "announcementsLinkedInSetMode":
        professional = { ...professional, mode: String(input.mode ?? "off") };
        return { ok: true, status: professional };
      case "announcementsLinkedInBegin": return { ok: true, authorizeUrl: "#demo-linkedin-authorize", state: "demo" };
      case "announcementsLinkedInComplete":
        professional = { ...professional, connection: "connected", scopes: ["w_organization_social"], connectedAt: "2026-12-24T08:05:00Z", accessExpiresAt: "2027-02-22T08:05:00Z", accessDaysLeft: 60, refreshHealth: { healthy: true, error: null } };
        return { ok: true, status: professional };
      case "announcementsLinkedInDisconnect":
        professional = { ...professional, connection: "not_connected", scopes: [], connectedAt: null, accessExpiresAt: null, accessDaysLeft: null, refreshHealth: { healthy: false, error: null } };
        return { ok: true, status: professional };
      default: return { ok: false, error: "unknown_operation" };
    }
  }) as unknown as AnnouncementsApi;
  return api;
}

/** Mirrors the function's rule checks and stamping: an unchanged rule keeps its date, a new or changed one gets now. Rules are numbered from 1. */
function checkRules(proposed: unknown, mode: string, stored: AnnouncementRule[]): { rules: AnnouncementRule[] } | { failure: { error: string; message: string } } {
  const fail = (error: string, message: string) => ({ failure: { error, message } });
  if (!Array.isArray(proposed)) return fail("rules_invalid", "Rules must be a list.");
  const rules: AnnouncementRule[] = [];
  for (const [index, entry] of (proposed as Partial<AnnouncementRule>[]).entries()) {
    const n = index + 1;
    const types = Array.isArray(entry?.storyTypes) ? entry.storyTypes : [];
    if (types.length === 0 || types.some((type) => type !== "article" && type !== "post")) return fail("types_invalid", `Rule ${n} has no Story types. Choose Articles, Posts or both.`);
    const stars = entry.minStars;
    if (typeof stars !== "number" || !Number.isInteger(stars) || stars > 5) return fail("stars_invalid", `Rule ${n} needs a minimum star rating from 3 to 5.`);
    if (stars < 3) return fail("below_quality_floor", `Rule ${n} can't go below your quality floor of 3 stars.`);
    if (entry.sections !== undefined && !Array.isArray(entry.sections)) return fail("sections_invalid", `Rule ${n} has sections that are not a list.`);
    const rule: AnnouncementRule = { storyTypes: [...new Set(types)], sections: [...new Set(entry.sections ?? [])], minStars: stars };
    const repeated = rules.findIndex((earlier) => matchingSavedRule(rule, [earlier]));
    if (repeated >= 0) return fail("rule_repeated", `Rule ${n} repeats rule ${repeated + 1}.`);
    rules.push({ ...rule, effectiveFrom: matchingSavedRule(rule, stored)?.effectiveFrom ?? new Date().toISOString().replace(/\.\d{3}Z$/, "Z") });
  }
  if (rules.length === 0 && mode !== "off") return fail("rules_needed", "Add at least one rule before choosing Dry run or On.");
  return { rules };
}

function connectedStatus(base: XStatus): XStatus {
  return {
    ...base, connection: "connected", handle: DEMO_REDIRECT_HANDLE, accountId: "1001", scopes: ["tweet.write", "tweet.read", "users.read", "offline.access"],
    connectedAt: "2026-11-13T08:05:00Z", lastRefreshAt: "2026-11-13T08:05:00Z", refreshHealth: { healthy: true, error: null },
  };
}
