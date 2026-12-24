import assert from "node:assert/strict";
import { test } from "node:test";
import { schema } from "../amplify/data/schema";
import { assertMayChangeSummaryCounts } from "../amplify/functions/newsroom-summary/handler";

const transformedSchemaText = (schema as unknown as { transform: () => { schema: string } }).transform().schema;
const updateFieldLine = transformedSchemaText.split("\n").find((line) => line.includes("updateNewsroomSummary(")) ?? "";

const editorFromUserPool = { sub: "editor-sub", claims: { "cognito:groups": ["editor"] }, groups: ["editor"] };
const signedInAccountThroughIdentityPool = {
  accountId: "111122223333",
  userArn: "arn:aws:sts::111122223333:assumed-role/amplify-auth-role/CognitoIdentityCredentials",
  cognitoIdentityId: "us-east-1:aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
  cognitoIdentityPoolId: "us-east-1:pool",
  cognitoIdentityAuthType: "authenticated",
};
const routerWithItsOwnRole = {
  accountId: "111122223333",
  userArn: "arn:aws:sts::111122223333:assumed-role/papyrus-monitoring-router/router-function",
};

test("the update field takes the editor and admin groups and IAM callers", () => {
  assert.notEqual(updateFieldLine, "", "the field is in the transformed schema");
  assert.match(updateFieldLine, /@aws_cognito_user_pools\(cognito_groups: \[[^\]]*"editor"[^\]]*\]\)/);
  assert.match(updateFieldLine, /@aws_iam/);
});

test("a signed-in account that is not an editor, arriving as an identity pool role, is refused", () => {
  assert.throws(() => assertMayChangeSummaryCounts(signedInAccountThroughIdentityPool), /Only an editor or admin/);
});

test("an editor signed in through the user pool and a worker with its own IAM role are let through", () => {
  assert.doesNotThrow(() => assertMayChangeSummaryCounts(editorFromUserPool));
  assert.doesNotThrow(() => assertMayChangeSummaryCounts(routerWithItsOwnRole));
});
