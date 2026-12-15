import { DynamoDBClient, GetItemCommand, TransactWriteItemsCommand, type TransactWriteItem } from "@aws-sdk/client-dynamodb";
import { randomUUID } from "node:crypto";
import type { CurationCaller } from "../shared/curation-caller";
import { marshalValue } from "./reference-lineage-guard";

type Declaration = Record<string, unknown>;
export type RatingArguments = { provenance?: Declaration | null; operationId?: string | null };
type Story = { id: string; lineageId?: string | null; tenantId?: string | null; versionState?: string | null; updatedAt?: string | null;
  starRevision?: string | null; starRating?: number | null; starRatedBy?: string | null; starRatedAt?: string | null };

export function verifiedStoryActor(caller: CurationCaller, value: Declaration | null | undefined) {
  const supplied = value ?? (caller.lane === "newsroom-session" || caller.lane === "unseparated-session" ? { actorKind: "person" } : {});
  const fields: Record<string, string> = {};
  if (supplied.actorKind === "agent") {
    if (!["interactive", "autonomous"].includes(String(supplied.executionMode))) throw new Error("Declare executionMode interactive or autonomous.");
    if (!["reported", "unavailable"].includes(String(supplied.modelVersionStatus))) throw new Error("Declare whether the model version is reported or unavailable.");
    const required = ["actorKind", "executionMode", "agentVendor", "agentProduct", "modelName", "modelVersionStatus"];
    if (supplied.modelVersionStatus === "reported") required.push("modelVersion");
    for (const name of required) {
      const raw = supplied[name];
      if (typeof raw !== "string" || !raw.trim()) throw new Error(`Declare a nonempty ${name}.`);
      fields[name] = raw.trim();
    }
  } else if (supplied.actorKind === "person" && caller.lane !== "mcp-session" && caller.lane !== "iam") {
    fields.actorKind = "person";
  } else {
    throw new Error("Declare the person or agent who rated the Story.");
  }
  if (Object.keys(supplied).some(key => supplied[key] != null && !Object.hasOwn(fields, key))) throw new Error("Unexpected Story provenance field.");
  if ("sub" in caller) {
    fields.actorSub = caller.sub;
    if (fields.executionMode === "interactive") fields.onBehalfOfSub = caller.sub;
  }
  return { ...fields, actorKind: fields.actorKind };
}

const encode = (row: Record<string, unknown>) => Object.fromEntries(Object.entries(row).map(([k, v]) => [k, marshalValue(v)]));

/** Capture the previous private rating while the exact observed Story row still owns it. */
export async function commitRating(item: Story, lineageId: string, stars: number | null, ratedBy: string,
    caller: CurationCaller, args: RatingArguments): Promise<void> {
  const table = process.env.PAPYRUS_ITEM_TABLE;
  const activity = process.env.PAPYRUS_STORY_ACTIVITY_TABLE;
  if (!table || !activity) throw new Error("Story rating tables are not configured.");
  const provenance = verifiedStoryActor(caller, args.provenance);
  const operationId = args.operationId ?? randomUUID();
  if (!operationId.trim() || operationId.length > 160) throw new Error("Invalid rating operation ID.");
  const db = new DynamoDBClient({});
  const tenant = item.tenantId ?? null;
  const before = { stars: item.starRating ?? null, actor: item.starRatedBy ?? null, at: item.starRatedAt ?? null };
  const after = { stars, actor: stars === null ? null : ratedBy, at: stars === null ? null : new Date().toISOString() };
  const changed = before.stars !== after.stars || before.actor !== after.actor;
  const at = after.at ?? new Date().toISOString();
  const names: Record<string, string> = {};
  const values: Record<string, ReturnType<typeof marshalValue>> = {};
  const clauses = ["attribute_exists(id)"];
  for (const key of ["tenantId", "lineageId", "versionState", "updatedAt", "starRevision", "starRating", "starRatedBy", "starRatedAt"] as const) {
    names["#" + key] = key;
    const value = item[key];
    if (value == null) {
      clauses.push(`(attribute_not_exists(#${key}) OR attribute_type(#${key}, :nullType))`);
      values[":nullType"] = { S: "NULL" };
    } else {
      clauses.push(`#${key} = :${key}`);
      values[":" + key] = marshalValue(value);
    }
  }
  const check = { TableName: table, Key: { id: { S: item.id } }, ConditionExpression: clauses.join(" AND "), ExpressionAttributeNames: names, ExpressionAttributeValues: values };
  const writes: TransactWriteItem[] = [];
  if (changed) {
    values[":newRevision"] = { S: "rating:" + randomUUID() };
    let update = "SET #starRevision = :newRevision";
    if (stars === null) {
      update += " REMOVE #starRating, #starRatedBy, #starRatedAt";
    } else {
      Object.assign(values, encode({ ":newStars": stars, ":newBy": ratedBy, ":newAt": at }));
      update += ", #starRating = :newStars, #starRatedBy = :newBy, #starRatedAt = :newAt";
    }
    writes.push({ Update: { ...check, UpdateExpression: update } });
    writes.push({ Put: { TableName: activity, ConditionExpression: "attribute_not_exists(storyKey)", Item: encode({
      storyKey: JSON.stringify([tenant, lineageId]), eventKey: at + "#" + operationId, occurredAt: at,
      kind: "rating", sourceKind: "Item", sourceId: item.id, versionId: item.id, visibility: "private",
      lineageId, tenantId: tenant, operationId, provenance, before, after,
    }) } });
  } else {
    writes.push({ ConditionCheck: check });
  }
  // Receipts are keyed separately from history so they never occupy a page of editorial events.
  const receiptKey = encode({ storyKey: JSON.stringify(["ratingOperation", tenant, lineageId, operationId]), eventKey: "receipt" });
  const fingerprint = JSON.stringify([item.id, stars, ratedBy, provenance]);
  if (args.operationId) writes.push({ Put: { TableName: activity, ConditionExpression: "attribute_not_exists(storyKey)",
    Item: { ...receiptKey, fingerprint: { S: fingerprint } } } });
  try {
    await db.send(new TransactWriteItemsCommand({ TransactItems: writes }));
  } catch (error) {
    const failure = error as { name?: string; CancellationReasons?: Array<{ Code?: string }> };
    if (failure.name !== "TransactionCanceledException") throw error;
    if (args.operationId && failure.CancellationReasons?.at(-1)?.Code === "ConditionalCheckFailed") {
      const receipt = await db.send(new GetItemCommand({ TableName: activity, Key: receiptKey, ConsistentRead: true }));
      if (receipt.Item?.fingerprint?.S === fingerprint) return;
      throw new Error("Rating operation ID already belongs to a different request.");
    }
    if (failure.CancellationReasons?.some(reason => reason.Code === "ConditionalCheckFailed")) {
      throw new Error("stale_revision: The Story changed. Refresh the card and try again.");
    }
    throw error;
  }
}
