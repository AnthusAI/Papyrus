/** The operations the function serves. The console client and the schema both read this list, so they cannot drift apart. */
export const ANNOUNCEMENT_QUERY_OPERATIONS = ["announcementsSettings", "announcementsXStatus", "announcementsXUsage", "announcementsXSpend", "opportunitiesRunHistory", "opportunitiesInbox"] as const;
export const ANNOUNCEMENT_MUTATION_OPERATIONS = [
  "announcementsSaveSettings", "announcementsPause", "announcementsXSaveApp", "announcementsXBegin", "announcementsXComplete", "announcementsXDisconnect",
] as const;

/** Editor-only search and review. A search can bill reads; review never contacts X. */
export const OPPORTUNITY_MUTATION_OPERATIONS = ["opportunitiesXSearch", "opportunitiesDecide"] as const;
