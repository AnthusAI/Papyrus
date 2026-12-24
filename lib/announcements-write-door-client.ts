"use client";

/**
 * The newsroom's front end for the announcements write door: `announcementsWrite`, which takes a person's decision about one Delivery. The draft editor saves the next version of
 * a Delivery's words through it (`announcements_draft`, or `announcements_thread_save` for a thread) and a person moves its send time (`announcements_schedule`). The door takes who is asking from the signed-in session and writes with the service's own role, because the person's own
 * credential may not write Delivery records; the browser only says which operation and its input. A request id names each save, so a retried request is the same save.
 */
import { generateClient } from "aws-amplify/data";
import { configureAmplifyClient } from "../components/amplify-client-provider";
import { callImageOperation, type ImageEnvelope, type ImageOperations } from "./images/operations.generated";

const GRAPHQL_WRITE = `mutation AnnouncementsWrite($op: String!, $input: AWSJSON, $requestId: ID!) { announcementsWrite(op: $op, input: $input, requestId: $requestId) }`;

/** What the draft editor asks of the write door: a words-only save, the start of a Story's thread before it publishes, a whole-thread save, and a person's move of the send time. The demo answers it from memory. */
export type EditorWriteOperation = "announcements_draft" | "announcements_thread_start" | "announcements_thread_save" | "announcements_schedule";
export type AnnouncementsWriteDoor = <Name extends EditorWriteOperation>(op: Name, input: ImageOperations[Name]["input"]) => Promise<ImageEnvelope<ImageOperations[Name]["result"]>>;

/** Everything the write door takes from the newsroom: the draft editor's saves and schedule, and Today's Stop (`announcements_withdraw`, which only stops what has not gone). */
type WriteOperation = EditorWriteOperation | "announcements_withdraw" | LearnedRulesWriteOperation;

/** What the learned rules page asks of the write door: an admin accepts, rejects or retires a learned rule, or turns an example off. */
export type LearnedRulesWriteOperation = "announcements_learned_rules_accept" | "announcements_learned_rules_reject" | "announcements_learned_rules_retire" | "announcements_example_stop";
type AnyWriteDoor = <Name extends WriteOperation>(op: Name, input: ImageOperations[Name]["input"]) => Promise<ImageEnvelope<ImageOperations[Name]["result"]>>;

const writeDoor: AnyWriteDoor = (op, input) => callImageOperation(op, input, async ({ op: name, input: body }) => {
  configureAmplifyClient();
  const client = generateClient({ authMode: "userPool" });
  const response = (await client.graphql({ query: GRAPHQL_WRITE, variables: { op: name, input: JSON.stringify(body ?? {}), requestId: crypto.randomUUID() } })) as { data?: Record<string, unknown>; errors?: { message?: string }[] };
  if (response.errors?.length) throw new Error("The announcements service did not answer. Nothing was saved.");
  const raw = response.data?.announcementsWrite;
  return typeof raw === "string" ? JSON.parse(raw) : raw;
});

export const announcementsWriteDoor: AnnouncementsWriteDoor = (op, input) => writeDoor(op, input);

/** Stops a Delivery that has not gone, as the signed-in person. Refused in words (never half done) when it already went. */
export const stopDelivery = (delivery: string) => writeDoor("announcements_withdraw", { delivery });

/** What the learned rules page sends: one of the four changes an admin makes to what the drafter learned. The door checks the admin and sends the rules document change to the site's agent-policy function. */
export const learnedRulesWriteDoor = <Name extends LearnedRulesWriteOperation>(op: Name, input: ImageOperations[Name]["input"]) => writeDoor(op, input);
