/** Words for the Today page's failure groups: the reason a run failed in plain words, and whether a group failed in the last 24 hours.
 *  The reason codes come from src/papyrus_content/run_outcomes.py; a code this file does not know is shown as its own words, never hidden. */
import type { TodayFailureGroup } from "./today-overview";

const KNOWN_REASON_WORDS: Record<string, string> = {
  procedure_error: "The procedure stopped with an error",
  timed_out: "The run took too long and was stopped",
  invalid_outcome: "The procedure reported an outcome that is not allowed",
  policy_unreadable: "The site's policy could not be read",
  no_site_policy: "The site has no policy yet",
  door_responsibility_mismatch: "The site's write door refused the write: the run was not the one responsible for it",
  door_unknown_run: "The site's write door refused the write: it did not know the run",
};

const DOOR_PREFIX = "door_";

function humanised(code: string): string {
  const words = code.replace(/_/g, " ").trim();
  return words ? words.charAt(0).toUpperCase() + words.slice(1) : "";
}

/** The reason in plain words. A run that recorded no reason says so. */
export function failureReasonWords(reason: string | null | undefined): string {
  if (!reason) return "No reason was recorded";
  if (KNOWN_REASON_WORDS[reason]) return KNOWN_REASON_WORDS[reason];
  if (reason.startsWith(DOOR_PREFIX)) return `The site's write door refused a write: ${humanised(reason.slice(DOOR_PREFIX.length)).toLowerCase()}`;
  return humanised(reason);
}

const DAY_MS = 24 * 60 * 60 * 1000;

/** A group whose newest failure is within 24 hours of the page's own time (asOf). A group with no time is not recent. */
export function failedInLast24Hours(group: Pick<TodayFailureGroup, "lastAt">, asOf: string): boolean {
  const last = Date.parse(group.lastAt ?? ""), now = Date.parse(asOf);
  return Number.isFinite(last) && Number.isFinite(now) && now - last <= DAY_MS && last <= now + DAY_MS;
}

/** The group's line: what failed, how many runs, and the latest time. */
export function failureGroupLine(group: Pick<TodayFailureGroup, "title" | "count" | "lastLocal" | "lastAt">): string {
  const runs = `${group.count} ${group.count === 1 ? "run" : "runs"}`;
  return `${group.title} · ${runs} · latest ${group.lastLocal ?? group.lastAt ?? "time unknown"}`;
}
