import type { AmplifyDynamoDbTableWrapper } from "@aws-amplify/graphql-api-construct";

/** The Item attribute DynamoDB's time to live reads (epoch seconds). Only the catalog row of an unused picture upload slot carries it (PPY-38723e). */
export const ITEM_EXPIRY_ATTRIBUTE = "expiresAt";

/**
 * Turn on time to live for the Item table, on `expiresAt`. A property change of the existing table: no index is added and nothing is replaced. A row without the attribute is
 * never removed, so every Item but an unused upload slot's is untouched. Returns whether the table was there to change (a schema without Item has none).
 */
export function enableItemExpiry(amplifyDynamoDbTables: Record<string, AmplifyDynamoDbTableWrapper>): boolean {
  const item = amplifyDynamoDbTables.Item;
  if (!item) return false;
  item.timeToLiveAttribute = { attributeName: ITEM_EXPIRY_ATTRIBUTE, enabled: true };
  return true;
}
