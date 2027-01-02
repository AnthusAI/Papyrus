import assert from "node:assert/strict";
import { Kind, parse, print, valueFromASTUntyped } from "graphql";
import { schema } from "../amplify/data/schema";

import { App, Stack } from "aws-cdk-lib";
import { Template } from "aws-cdk-lib/assertions";
import { Code, Function as LambdaFunction, Runtime } from "aws-cdk-lib/aws-lambda";
import { allowStoryActivityAppend, createStoryActivityTable } from "../amplify/data/story-activity";

const document = parse(schema.transform().schema);
function field(type: string, name: string) {
  const definition = document.definitions.find(node => node.kind === Kind.OBJECT_TYPE_DEFINITION && node.name.value === type);
  assert.ok(definition?.kind === Kind.OBJECT_TYPE_DEFINITION, type);
  return definition.fields?.find(node => node.name.value === name);
}

for (const model of ["Item", "AssignmentEvent", "ReviewRequest", "Message", "ModelAttachment", "SemanticRelation", "ItemTag", "MediaAsset"]) {
  assert.equal(print(field(model, "provenance")!.type), "StoryActorProvenance", model);
  assert.equal(print(field(model, "operationId")!.type), "String", model);
}
for (const name of ["agentVendor", "agentProduct", "modelName", "modelVersion", "modelVersionStatus", "actorKind", "executionMode", "actorSub", "onBehalfOfSub", "publicDisplayName"]) {
  assert.ok(field("StoryActorProvenance", name), name);
}
assert.equal(field("PublishedItem", "provenance"), undefined);
assert.equal(print(field("EditorialCheckSettings", "spimesRolloutAt")!.type), "AWSDateTime");
assert.equal(print(field("EditorialCheckSettings", "spimesMode")!.type), "String");
for (const name of ["setItemStars", "agentSetItemStars"]) {
  const args = field("Mutation", name)?.arguments;
  assert.equal(print(args!.find(arg => arg.name.value === "provenance")!.type), "StoryActorProvenanceInput");
  assert.equal(print(args!.find(arg => arg.name.value === "operationId")!.type), "String");
}
const query = field("Query", "storyActivityPage")!;
assert.deepEqual(query.arguments!.map(arg => [arg.name.value, print(arg.type)]), [["lineageId", "ID!"], ["limit", "Int"], ["cursor", "String"], ["tenantId", "String"]]);
const rules = query.directives!.find(directive => directive.name.value === "auth")!.arguments!.find(arg => arg.name.value === "rules")!;
assert.deepEqual(valueFromASTUntyped(rules.value)[0].groups, ["editor", "admin"]);
assert.deepEqual(valueFromASTUntyped(rules.value)[1].provider, "identityPool");   // the operator's IAM profile; the function refuses every principal but an editor and the account's own IAM principals
assert.equal(valueFromASTUntyped(rules.value).length, 2);
assert.equal(field("Query", "listStoryActivities"), undefined);
console.log("Spime schema supports old writers, structured provenance and a private story-scoped query");

const stack = new Stack(new App(), "SpimeSchema");
const activityTable = createStoryActivityTable(stack);
const writer = new LambdaFunction(stack, "Writer", {
  runtime: Runtime.NODEJS_22_X, handler: "index.handler", code: Code.fromInline("exports.handler = () => {}"),
});
allowStoryActivityAppend(writer, activityTable);
const template = Template.fromStack(stack);
const [activity] = Object.values(template.findResources("AWS::DynamoDB::Table"));
assert.deepEqual(activity.Properties.KeySchema, [
  { AttributeName: "storyKey", KeyType: "HASH" },
  { AttributeName: "eventKey", KeyType: "RANGE" },
]);
assert.equal(activity.Properties.GlobalSecondaryIndexes, undefined);
assert.equal(activity.Properties.LocalSecondaryIndexes, undefined);
assert.equal(activity.DeletionPolicy, "Retain");
const [policy] = Object.values(template.findResources("AWS::IAM::Policy"));
assert.deepEqual(policy.Properties.PolicyDocument.Statement.map((statement: {Action: string}) => statement.Action), ["dynamodb:PutItem"]);
console.log("StoryActivity has a composite primary key, zero secondary indexes and a table-scoped append grant");
