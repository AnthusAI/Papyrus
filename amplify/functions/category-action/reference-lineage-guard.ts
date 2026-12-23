/**
 * The lineage guard for a hosted-MCP Reference decision.
 *
 * A Reference version is made by writing the next version's row (`<lineage>-v<n+1>`, current) and then marking the old row superseded
 * (`prepare_versioned_knowledge_records`). Between the two, the old row still reads "current", so a decision that only checks the row it read
 * could land on a version that has already been replaced. The decision therefore commits as one DynamoDB transaction: the conditional update
 * of the row the card showed (still current, same lineage, same revision, the backend's tenant) together with a check that the next version's
 * row does not exist. A creator that wrote the next version first makes the transaction fail; a creator that writes it after the decision finds
 * the old row changed, and the handler's read-back reports the move as stale.
 */
import type { TransactWriteItemsCommandInput, AttributeValue } from "@aws-sdk/client-dynamodb";

export type GuardedReferenceDecision = {
  tableName: string;
  referenceId: string;
  lineageId: string;
  versionNumber: number;
  expectedRevision: string;
  /** The backend's tenant, or null on a backend with none. A row stamped for another tenant is never decided. */
  tenant: string | null;
  /** The fields the decision writes; null removes the attribute, as the data client's update does. */
  fields: Record<string, unknown>;
};

export function nextReferenceVersionId(lineageId: string, versionNumber: number): string {
  return `${lineageId}-v${versionNumber + 1}`;
}

/**
 * The Reference's `a.json()` fields that a decision writes. The data client stores one as an attribute map; a direct write must too, because
 * AppSync encodes the stored value when it is read, and a stored text comes back as JSON text inside JSON text, which readers cannot use.
 */
const JSON_DOCUMENT_FIELDS = new Set(["curationDelegation"]);

function storedForm(field: string, value: unknown): unknown {
  return JSON_DOCUMENT_FIELDS.has(field) && typeof value === "string" ? JSON.parse(value) : value;
}

export function marshalValue(value: unknown): AttributeValue {
  if (value === null || value === undefined) return { NULL: true };
  if (typeof value === "string") return { S: value };
  if (typeof value === "number") return { N: String(value) };
  if (typeof value === "boolean") return { BOOL: value };
  if (Array.isArray(value)) return { L: value.map(marshalValue) };
  if (typeof value === "object") return { M: Object.fromEntries(Object.entries(value as Record<string, unknown>).map(([key, item]) => [key, marshalValue(item)])) };
  throw new Error("A Reference decision field has no stored form.");
}

export function guardedReferenceDecisionTransaction(decision: GuardedReferenceDecision): TransactWriteItemsCommandInput {
  if (!decision.tableName) throw new Error("The Reference table is not configured for agent decisions.");
  if (!Number.isInteger(decision.versionNumber) || decision.versionNumber < 1) throw new Error("The Reference has no version number to guard.");
  const names: Record<string, string> = { "#state": "versionState", "#lineage": "lineageId", "#updated": "updatedAt" };
  const values: Record<string, AttributeValue> = { ":current": { S: "current" }, ":lineage": { S: decision.lineageId }, ":revision": { S: decision.expectedRevision } };
  let condition = "#state = :current AND #lineage = :lineage AND #updated = :revision";
  if (decision.tenant) {
    names["#tenant"] = "tenantId";
    values[":tenant"] = { S: decision.tenant };
    // A row written before rows were stamped is the backend's own (the backend declares one publication); a row stamped otherwise is not.
    condition += " AND (attribute_not_exists(#tenant) OR #tenant = :tenant)";
  }
  const sets: string[] = [];
  const removes: string[] = [];
  Object.entries(decision.fields).filter(([key, value]) => key !== "id" && value !== undefined).forEach(([key, value], index) => {
    names[`#f${index}`] = key;
    if (value === null) removes.push(`#f${index}`);
    else { values[`:f${index}`] = marshalValue(storedForm(key, value)); sets.push(`#f${index} = :f${index}`); }
  });
  if (sets.length === 0) throw new Error("A Reference decision writes at least one field.");
  const expression = `SET ${sets.join(", ")}${removes.length ? ` REMOVE ${removes.join(", ")}` : ""}`;
  return { TransactItems: [
    { Update: { TableName: decision.tableName, Key: { id: { S: decision.referenceId } }, UpdateExpression: expression,
      ConditionExpression: condition, ExpressionAttributeNames: names, ExpressionAttributeValues: values } },
    { ConditionCheck: { TableName: decision.tableName, Key: { id: { S: nextReferenceVersionId(decision.lineageId, decision.versionNumber) } },
      ConditionExpression: "attribute_not_exists(id)" } },
  ] };
}

/** A cancelled transaction is a stale card (a changed row or a newer version), never a partial write. */
export function isGuardCancellation(error: unknown): boolean {
  return (error as { name?: string } | null)?.name === "TransactionCanceledException";
}
