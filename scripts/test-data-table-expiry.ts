// The Item table removes an unused picture upload slot's catalog row by itself (PPY-38723e): time to live on `expiresAt`, set by amplify/data-table-expiry.ts.
// Spec: features_backend/stories/image-upload-candidates.feature ("An upload slot nobody uses expires").
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { AmplifyDynamoDbTableWrapper } from "@aws-amplify/graphql-api-construct";
import { App, CfnResource, Stack } from "aws-cdk-lib";
import { Template } from "aws-cdk-lib/assertions";
import { ITEM_EXPIRY_ATTRIBUTE, enableItemExpiry } from "../amplify/data-table-expiry";

const ROOT = path.resolve(__dirname, "..");
const MODEL_NAMES = ["Item", "Reference", "MediaAsset"];

function synthesize(enable: boolean) {
  const stack = new Stack(new App(), "Data", { env: { account: "123456789012", region: "us-east-1" } });
  const tables: Record<string, AmplifyDynamoDbTableWrapper> = {};
  for (const name of MODEL_NAMES) {
    tables[name] = new AmplifyDynamoDbTableWrapper(new CfnResource(stack, `${name}Managed`, {
      type: "Custom::AmplifyDynamoDBTable",
      properties: { tableName: `${name}-test`, billingMode: "PAY_PER_REQUEST" },
    }));
  }
  const changed = enable ? enableItemExpiry(tables) : false;
  return { resources: (Template.fromStack(stack).toJSON() as { Resources: Record<string, { Type: string; Properties: Record<string, unknown> }> }).Resources, changed };
}

const on = synthesize(true);
const off = synthesize(false);
assert.equal(on.changed, true);
const idOf = (name: string) => Object.keys(on.resources).find((id) => id.startsWith(`${name}Managed`))!;

assert.deepEqual(on.resources[idOf("Item")].Properties.timeToLiveSpecification, { attributeName: ITEM_EXPIRY_ATTRIBUTE, enabled: true }, "the Item table expires rows on expiresAt");
for (const name of MODEL_NAMES.filter((model) => model !== "Item")) {
  assert.equal(on.resources[idOf(name)].Properties.timeToLiveSpecification, undefined, `${name} has no time to live`);
}
assert.deepEqual(Object.keys(on.resources).sort(), Object.keys(off.resources).sort(), "no resource is added, removed or renamed");
for (const name of MODEL_NAMES) {
  const { timeToLiveSpecification: _ignored, ...rest } = on.resources[idOf(name)].Properties;
  assert.deepEqual(rest, off.resources[idOf(name)].Properties, `${name} differs only in its time to live, a property change of the existing table`);
}
assert.equal(enableItemExpiry({}), false, "a schema without Item changes nothing");

// The attribute is a field of the Item model in both schema sources, as epoch seconds, and every site's backend turns it on.
for (const source of ["amplify/data/schema.ts", "amplify/data/resource.ts"]) {
  const text = readFileSync(path.join(ROOT, source), "utf8");
  const item = text.slice(text.search(/\n  Item: (a|modelWithoutSubscriptions)/), text.indexOf(".secondaryIndexes(", text.search(/\n  Item: (a|modelWithoutSubscriptions)/)));
  assert.match(item, /\n      expiresAt: a\.timestamp\(\),/, `${source}: Item.expiresAt is an epoch-seconds timestamp`);
}
assert.match(readFileSync(path.join(ROOT, "amplify/site-backend.ts"), "utf8"), /enableItemExpiry\(backend\.data\.resources\.cfnResources\.amplifyDynamoDbTables\)/);

console.log("item expiry: ok");
