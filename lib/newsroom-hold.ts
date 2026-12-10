/**
 * The newsroom write hold, seen from the console: the one plain message, the recognizer for a write the hold refused, and the banner text.
 * The Python side (src/papyrus_content/newsroom_hold.py) says the same words; docs/site-hosting.md#holding-a-newsroom-for-a-move explains the hold.
 */
export const NEWSROOM_HOLD_OPENING = "This newsroom is on hold for a move";
const NEWSROOM_HOLD_ENDING = "Reading works; saving is refused until the hold is lifted.";
const EXPLICIT_DENY_PATTERN = /explicit deny in a resource-based policy/i;
const REFUSED_ACTION_PATTERN = /\b(?:dynamodb|s3):[A-Za-z]+/i;
const ACCESS_DENIED_PATTERN = /access\s?denied|not authorized/i;

export type NewsroomHoldState = { held: boolean; since: string | null };

export function formatHoldMoment(since: string | Date): string {
  const moment = since instanceof Date ? since : new Date(since);
  if (Number.isNaN(moment.getTime())) return String(since);
  return moment.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

export function newsroomHoldMessage(since?: string | Date | null): string {
  return since ? `${NEWSROOM_HOLD_OPENING} since ${formatHoldMoment(since)}. ${NEWSROOM_HOLD_ENDING}` : `${NEWSROOM_HOLD_OPENING}. ${NEWSROOM_HOLD_ENDING}`;
}

export function newsroomHoldBannerText(since?: string | Date | null): string {
  return since ? `${NEWSROOM_HOLD_OPENING} since ${formatHoldMoment(since)}.` : `${NEWSROOM_HOLD_OPENING}.`;
}

export function isNewsroomHoldRefusal(text: string): boolean {
  return text.includes(NEWSROOM_HOLD_OPENING) || (EXPLICIT_DENY_PATTERN.test(text) && REFUSED_ACTION_PATTERN.test(text));
}

/** The plain message when `text` says a write was refused by the hold; otherwise `text` unchanged. */
export function plainWriteFailure(text: string): string {
  if (text.includes(NEWSROOM_HOLD_OPENING)) return text.slice(text.indexOf(NEWSROOM_HOLD_OPENING));
  return isNewsroomHoldRefusal(text) ? newsroomHoldMessage() : text;
}

export function looksLikeAccessDenied(text: string): boolean {
  return ACCESS_DENIED_PATTERN.test(text);
}

/**
 * The error to show for a failed write. A refusal that names the hold becomes the plain message. A bare "access denied" (the browser's storage upload does not always say why)
 * is checked against the hold itself: when the newsroom is held, the plain message with the time replaces it; otherwise the original error stands.
 */
export async function explainFailedWrite(error: unknown, readHold: () => Promise<NewsroomHoldState>): Promise<Error> {
  const original = error instanceof Error ? error : new Error(String(error));
  const text = `${original.name} ${original.message}`;
  if (isNewsroomHoldRefusal(text)) return new Error(plainWriteFailure(original.message));
  if (!looksLikeAccessDenied(text)) return original;
  const hold = await readHold();
  return hold.held ? new Error(newsroomHoldMessage(hold.since)) : original;
}

export function parseNewsroomHoldState(data: unknown): NewsroomHoldState {
  const raw = typeof data === "string" ? (JSON.parse(data) as unknown) : data;
  if (typeof raw !== "object" || raw === null) throw new Error("The newsroom hold answer was not an object.");
  const record = raw as Record<string, unknown>;
  return { held: record.held === true, since: typeof record.since === "string" ? record.since : null };
}
