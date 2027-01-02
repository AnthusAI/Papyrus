"use client";

/**
 * The newsroom's front end for an issue Story's operations (PPY-2c29e5): the read through `announcementsRead` (`announcements_issue_show`) and a person's changes through
 * `announcementsWrite` (`announcements_issue_remove`, `_restore`, `_rewrite` and `_approve`). They are rows of the one operation table, so the command line and the MCP tools are the same calls.
 * The door takes who is asking from the signed-in session; a change names the Story version the page read, so a stale one is refused with who replaced it and the page reads again.
 */
import { generateClient } from "aws-amplify/data";
import { configureAmplifyClient } from "../components/amplify-client-provider";
import { callImageOperation, type AnnouncementsIssueShowResult, type ImageEnvelope } from "./images/operations.generated";
import type { DoorAnswer, IssueDoor, IssueView } from "./issue-story";

const GRAPHQL_READ = `query AnnouncementsRead($op: String!, $input: AWSJSON) { announcementsRead(op: $op, input: $input) }`;
const GRAPHQL_WRITE = `mutation AnnouncementsWrite($op: String!, $input: AWSJSON, $requestId: ID!) { announcementsWrite(op: $op, input: $input, requestId: $requestId) }`;

const read = (op: string, input: unknown) => callImageOperation(op as never, input as never, async ({ op: name, input: body }) => {
  configureAmplifyClient();
  const client = generateClient({ authMode: "userPool" });
  const response = (await client.graphql({ query: GRAPHQL_READ, variables: { op: name, input: JSON.stringify(body ?? {}) } })) as { data?: Record<string, unknown>; errors?: unknown[] };
  if (response.errors?.length) throw new Error("The announcements service did not answer. It may not be on this site yet.");
  const raw = response.data?.announcementsRead;
  return typeof raw === "string" ? JSON.parse(raw) : raw;
});

const write = (op: string, input: unknown) => callImageOperation(op as never, input as never, async ({ op: name, input: body }) => {
  configureAmplifyClient();
  const client = generateClient({ authMode: "userPool" });
  const response = (await client.graphql({ query: GRAPHQL_WRITE, variables: { op: name, input: JSON.stringify(body ?? {}), requestId: crypto.randomUUID() } })) as { data?: Record<string, unknown>; errors?: unknown[] };
  if (response.errors?.length) throw new Error("The announcements service did not answer. Nothing was changed.");
  const raw = response.data?.announcementsWrite;
  return typeof raw === "string" ? JSON.parse(raw) : raw;
});

function answerOf(envelope: ImageEnvelope<AnnouncementsIssueShowResult>): DoorAnswer {
  if (envelope.ok) return { ok: true, view: envelope.result as IssueView };
  return { ok: false, message: envelope.error.message, code: envelope.error.code };
}

/** The panel's door for one issue, over the site: an issue Story's id, or the Delivery's id of an issue whose words are its Delivery's own. */
export function createIssueDoor(issue: string): IssueDoor {
  let version = 0;
  const remember = (answer: DoorAnswer) => { if (answer.ok) version = answer.view.version; return answer; };
  const show = async () => remember(answerOf(await read("announcements_issue_show", { issue }) as ImageEnvelope<AnnouncementsIssueShowResult>));
  const change = async (op: string, input: Record<string, unknown>): Promise<DoorAnswer> => {
    const answer = answerOf(await write(op, { issue, replaces: version, ...input }) as ImageEnvelope<AnnouncementsIssueShowResult>);
    return answer.ok ? remember(answer) : answer;
  };
  return {
    read: show,
    remove: (story, reason) => change("announcements_issue_remove", { story, reason }),
    restore: (story) => change("announcements_issue_restore", { story }),
    rewrite: (story, blurb) => change("announcements_issue_rewrite", { story, blurb }),
    approve: async () => { const answer = answerOf(await write("announcements_issue_approve", { issue }) as ImageEnvelope<AnnouncementsIssueShowResult>); return answer.ok ? show() : answer; },
  };
}
