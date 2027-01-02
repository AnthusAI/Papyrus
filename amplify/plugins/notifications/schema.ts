import { a } from "@aws-amplify/backend";
import { notificationsOps } from "./ops/resource";
import { functionHandler } from "../../data/function-handler";

/** The operation the signed-in command line, the hosted tools and the console call for a test copy of an issue. The function checks the groups again from the identity claims. */
export const NOTIFICATIONS_MUTATIONS = ["notificationsTestSend"];
const staff = ["editor", "admin"];

/**
 * The notifications plugin adds no GraphQL model: reader records are personal data kept in the plugin's own DynamoDB table. It adds one operation, which
 * mails one test copy of a roundup issue to the signed-in account's own address (`papyrus announcements deliveries test-send`).
 */
export function notificationsSchemaDefinitions(): Record<string, unknown> {
  const handler = functionHandler("notificationsOps", notificationsOps);
  return {
    notificationsTestSend: a.mutation().arguments({ input: a.json() }).returns(a.json()).authorization((allow) => [allow.groups(staff)]).handler(handler),
  };
}
