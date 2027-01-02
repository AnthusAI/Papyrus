import type { ReferenceRecord } from "./category-repository";
import { referenceFeedArrivalAt } from "./reference-feed-keys";
import { normalizeReferenceCurationStatus, starsOf } from "./reference-policy";

export const OPPORTUNITY_REFERENCE_DAYS = 14;
export const OPPORTUNITY_REFERENCE_MIN_STARS = 4;

/** Only newly filed, editor-rated and accepted sources. Highest rating first; newest breaks ties. */
export function opportunityReferenceShortlist(rows: readonly ReferenceRecord[], now = Date.now(), limit = 12): ReferenceRecord[] {
  const cutoff = now - OPPORTUNITY_REFERENCE_DAYS * 86400000;
  const arrival = (ref: ReferenceRecord) => Date.parse(ref.feedArrivalAt || referenceFeedArrivalAt(ref));
  const seen = new Set<string>();
  return rows.filter((ref) => ref.versionState === "current" &&
      normalizeReferenceCurationStatus(ref.curationStatus) === "accepted" &&
      starsOf(ref) >= OPPORTUNITY_REFERENCE_MIN_STARS &&
      arrival(ref) >= cutoff && arrival(ref) <= now)
    .sort((a, b) => starsOf(b) - starsOf(a) || arrival(b) - arrival(a) || a.id.localeCompare(b.id))
    .filter((ref) => {
      const key = ref.lineageId || ref.id;
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    }).slice(0, limit);
}
