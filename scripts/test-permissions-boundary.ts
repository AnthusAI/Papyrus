/**
 * Executes infra/amplify-app-shell/features/permissions-boundary.feature.
 *
 *   1. The environment setting: unset is off, set is a policy name, anything else fails.
 *   2. A tree that has every kind of role a backend has (L2 roles, a raw role, custom resource provider and auto-delete roles, roles of a
 *      nested stack and of a sibling stack) gets the boundary on all of them, and none when the setting is off.
 *   3. The app shell half (infra/amplify-app-shell/lib/permissions-boundary.test.ts), started inside that package (one copy of aws-cdk-lib).
 *
 * The whole Amplify backend synthesized with and without the variable takes many minutes and lives in
 * scripts/permissions-boundary-backend-synth.check.ts, which CI runs as its own step (package.json: test:permissions-boundary-backend-synth).
 */
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { App, CfnResource, CustomResource, NestedStack, RemovalPolicy, Stack } from "aws-cdk-lib";
import { Template } from "aws-cdk-lib/assertions";
import { UserPool } from "aws-cdk-lib/aws-cognito";
import { PolicyStatement, Role, ServicePrincipal } from "aws-cdk-lib/aws-iam";
import { Code, Function as LambdaFunction, Runtime } from "aws-cdk-lib/aws-lambda";
import { Bucket } from "aws-cdk-lib/aws-s3";
import { Provider } from "aws-cdk-lib/custom-resources";
import { PERMISSIONS_BOUNDARY_ENV, applyPermissionsBoundary, resolvePermissionsBoundaryName } from "../amplify/permissions-boundary";

const NAME = "acme-news-boundary";
const boundaryArn = { "Fn::Join": ["", ["arn:", { Ref: "AWS::Partition" }, ":iam::", { Ref: "AWS::AccountId" }, `:policy/${NAME}`]] };
const rolesOf = (template: any): any[] => Object.values<any>(template.Resources ?? {}).filter((resource) => resource.Type === "AWS::IAM::Role");

test("unset is off, a policy name is taken, anything else fails the synth and says what a name is", () => {
  assert.equal(resolvePermissionsBoundaryName({}), undefined);
  assert.equal(resolvePermissionsBoundaryName({ [PERMISSIONS_BOUNDARY_ENV]: NAME }), NAME);
  assert.equal(resolvePermissionsBoundaryName({ [PERMISSIONS_BOUNDARY_ENV]: `  ${NAME}  ` }), NAME);
  for (const bad of ["", "   ", "acme/boundary", "acme boundary", "arn:aws:iam::123456789012:policy/acme-news-boundary", "x".repeat(129)]) {
    assert.throws(() => resolvePermissionsBoundaryName({ [PERMISSIONS_BOUNDARY_ENV]: bad }), /not an IAM managed policy name/, JSON.stringify(bad));
  }
});

function buildTree(boundary: string | undefined) {
  const app = new App();
  const root = new Stack(app, "Root", { env: { account: "111122223333", region: "us-east-1" } });
  const nested = new NestedStack(root, "Nested");
  const sibling = new Stack(app, "Sibling", { env: { account: "111122223333", region: "us-east-1" } });
  for (const scope of [root, nested, sibling]) {
    new Role(scope, "Plain", { assumedBy: new ServicePrincipal("lambda.amazonaws.com") });
    new LambdaFunction(scope, "Function", { runtime: Runtime.NODEJS_22_X, handler: "index.handler", code: Code.fromInline("exports.handler = async () => ({});") });
    new Bucket(scope, "Bucket", { autoDeleteObjects: true, removalPolicy: RemovalPolicy.DESTROY }); // the auto-delete custom resource provider role
    new UserPool(scope, "Pool"); // Cognito: the SMS role and the rest
    new CfnResource(scope, "Raw", { type: "AWS::IAM::Role", properties: { AssumeRolePolicyDocument: { Version: "2012-10-17", Statement: [] } } });
    const handler = new LambdaFunction(scope, "Handler", { runtime: Runtime.NODEJS_22_X, handler: "index.handler", code: Code.fromInline("exports.handler = async () => ({});") });
    const provider = new Provider(scope, "Provider", { onEventHandler: handler }); // the provider framework's own role
    new CustomResource(scope, "Custom", { serviceToken: provider.serviceToken });
    handler.addToRolePolicy(new PolicyStatement({ actions: ["s3:GetObject"], resources: ["*"] }));
  }
  const applied = applyPermissionsBoundary(root, boundary);
  return { app, stacks: [root, nested, sibling], applied };
}

test("every kind of role in the app, its nested stacks and its sibling stacks carries the boundary", () => {
  const { stacks, applied } = buildTree(NAME);
  assert.equal(applied, true);
  let count = 0;
  for (const stack of stacks) {
    const roles = rolesOf(Template.fromStack(stack).toJSON());
    assert.ok(roles.length >= 6, `${stack.node.id} has roles (${roles.length})`);
    for (const role of roles) {
      assert.deepEqual(role.Properties.PermissionsBoundary, boundaryArn);
      count += 1;
    }
  }
  assert.ok(count >= 18);
});

test("off: nothing is added and no role has a boundary", () => {
  const off = buildTree(undefined);
  assert.equal(off.applied, false);
  for (const stack of off.stacks) assert.ok(!JSON.stringify(Template.fromStack(stack).toJSON()).includes("PermissionsBoundary"));
  // No construct is added either, so the template is the one a tree that never heard of the setting makes.
  const plain = buildTree(undefined);
  for (const [index, stack] of off.stacks.entries()) assert.deepEqual(Template.fromStack(stack).toJSON(), Template.fromStack(plain.stacks[index]).toJSON());
});

test("the app shell half: the app shell and chat templates of every example site, validation of site.json", () => {
  const harness = fileURLToPath(new URL("../infra/amplify-app-shell/lib/permissions-boundary.test.ts", import.meta.url));
  // A child that is itself a test run must not think it is inside this one (node:test would skip the file).
  const { NODE_TEST_CONTEXT: _context, ...environment } = process.env;
  const result = spawnSync(process.execPath, ["--import", "tsx", "--test", harness], { stdio: "inherit", env: environment });
  if (result.error) throw result.error;
  assert.equal(result.status, 0);
});
