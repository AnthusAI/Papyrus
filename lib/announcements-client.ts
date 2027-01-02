"use client";

import { generateClient } from "aws-amplify/data";
import { ANNOUNCEMENT_MUTATION_OPERATIONS, ANNOUNCEMENT_QUERY_OPERATIONS, OPPORTUNITY_MUTATION_OPERATIONS } from "../amplify/functions/announcements/operations";
import type { AnnouncementFailure } from "./announcements-model";

export type AnnouncementOperation = (typeof ANNOUNCEMENT_QUERY_OPERATIONS)[number] | (typeof ANNOUNCEMENT_MUTATION_OPERATIONS)[number] | (typeof OPPORTUNITY_MUTATION_OPERATIONS)[number]
  | "opportunitiesInbox" | "opportunitiesDecide";
export type AnnouncementsApi = <T extends object = Record<string, unknown>>(operation: AnnouncementOperation, input?: Record<string, unknown>) => Promise<({ ok: true } & T) | AnnouncementFailure>;

type GraphQLResult = { data?: Record<string, unknown>; errors?: { message?: string; errorType?: string }[] };

export function announcementOperationDocument(operation: AnnouncementOperation): string {
  if (operation === "opportunitiesInbox") return "query OpportunitiesInbox($op: String!, $input: AWSJSON) { announcementsRead(op: $op, input: $input) }";
  if (operation === "opportunitiesDecide") return "mutation OpportunitiesDecide($op: String!, $input: AWSJSON, $requestId: ID!) { announcementsWrite(op: $op, input: $input, requestId: $requestId) }";
  const kind = ([...ANNOUNCEMENT_MUTATION_OPERATIONS, ...OPPORTUNITY_MUTATION_OPERATIONS] as readonly string[]).includes(operation) ? "mutation" : "query";
  const title = operation.charAt(0).toUpperCase() + operation.slice(1);
  return `${kind} ${title}($input: AWSJSON) { ${operation}(input: $input) }`;
}

/** What the page sends a GraphQL request through: Amplify's `client.graphql`, or a fake in tests. */
export type AnnouncementsTransport = (request: { query: string; variables: { input: string; op?: string; requestId?: string } }) => Promise<unknown>;

/** Calls one operation through `transport`. The browser holds no table name, key or secret; the function checks the role again. */
export function announcementsApi(transport: AnnouncementsTransport): AnnouncementsApi {
  return async (operation, input = {}) => {
    let result: GraphQLResult;
    const reviewRead = operation === "opportunitiesInbox";
    const reviewWrite = operation === "opportunitiesDecide";
    const field = reviewRead ? "announcementsRead" : reviewWrite ? "announcementsWrite" : operation;
    const variables = { input: JSON.stringify(input),
      ...(reviewRead ? { op: "opportunities_inbox" } : {}),
      ...(reviewWrite ? { op: "opportunities_decide", requestId: crypto.randomUUID() } : {}),
    };
    try {
      result = (await transport({ query: announcementOperationDocument(operation), variables })) as GraphQLResult;
    } catch (error) {
      result = (error && typeof error === "object" && "errors" in error ? error : { errors: [{ message: "failed" }] }) as GraphQLResult;
    }
    if (result.errors?.some((entry) => /unauthorized|not authorized|forbidden/i.test(`${entry.errorType ?? ""} ${entry.message ?? ""}`))) {
      return { ok: false, error: "forbidden" };
    }
    const raw = result.data?.[field];
    if (result.errors?.length || raw === undefined || raw === null) return { ok: false, error: "unavailable", message: "The announcements service did not answer. It may not be deployed on this site yet." };
    const parsed = (typeof raw === "string" ? JSON.parse(raw) : raw) as { ok?: boolean };
    if (parsed && typeof parsed === "object" && "ok" in parsed) return parsed as never;
    return { ok: false, error: "unavailable", message: "The announcements service gave an answer this page does not understand." };
  };
}

/** Calls one operation through the site's authenticated API. */
export const callAnnouncements: AnnouncementsApi = announcementsApi((request) => generateClient({ authMode: "userPool" }).graphql(request) as Promise<unknown>);
