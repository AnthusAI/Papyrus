import { Aws, type Stack } from "aws-cdk-lib";
import { ManagedPolicy, PermissionsBoundary } from "aws-cdk-lib/aws-iam";
import type { Construct } from "constructs";

/**
 * Opt-in permissions boundary for a dedicated newsroom's roles (story PPY-61e96f; docs/account-pipeline.md, "Narrowed execution policy").
 *
 * An account bootstrapped with the narrowed CDK execution policy (infra/account/execution-policy.yaml) refuses `iam:CreateRole` for a
 * role that does not carry the boundary managed policy that stack creates (`<prefix>-boundary`, the output `BoundaryPolicyArn`).
 * The app shell sets `aws.permissionsBoundaryName` from `site.json`; it puts this variable on the Amplify app, and the backend synth
 * reads it here. Unset leaves every template exactly as it was. Set but empty or not an IAM policy name fails the synth.
 *
 * The boundary's ARN is built from the partition and account pseudo parameters, so no account id is written in Git or in the template.
 * `PermissionsBoundary` is CDK's own aspect: it visits every `AWS::IAM::Role` in the construct tree, L1, L2, raw custom resource
 * provider roles, and the roles of nested stacks, and writes `PermissionsBoundary` on each.
 */
export const PERMISSIONS_BOUNDARY_ENV = "PAPYRUS_PERMISSIONS_BOUNDARY_NAME";

/** IAM managed policy names: 1 to 128 of letters, digits and + = , . @ _ - (a path is not part of the name). */
export const POLICY_NAME_PATTERN = /^[A-Za-z0-9+=,.@_-]{1,128}$/;

export function resolvePermissionsBoundaryName(env: Record<string, string | undefined> = process.env): string | undefined {
  const raw = env[PERMISSIONS_BOUNDARY_ENV];
  if (raw === undefined) return undefined;
  const name = raw.trim();
  if (!POLICY_NAME_PATTERN.test(name)) {
    throw new Error(
      `${PERMISSIONS_BOUNDARY_ENV} is set to ${JSON.stringify(raw)}, which is not an IAM managed policy name (1 to 128 letters, digits and + = , . @ _ -). ` +
        `Set it to the name of the boundary policy of the account's execution policy stack (<prefix>-boundary), or leave it unset for a site that has no boundary.`,
    );
  }
  return name;
}

export function permissionsBoundaryArn(name: string): string {
  return `arn:${Aws.PARTITION}:iam::${Aws.ACCOUNT_ID}:policy/${name}`;
}

/**
 * Puts the boundary on every role in the whole app that `stack` belongs to (the root stack, its nested stacks, and any sibling stack Amplify
 * or a plugin adds), not only on `stack`. Returns false when the setting is off, and then adds nothing: the template is unchanged.
 */
export function applyPermissionsBoundary(stack: Stack, name: string | undefined): boolean {
  if (name === undefined) return false;
  const boundary = ManagedPolicy.fromManagedPolicyArn(stack, "PapyrusPermissionsBoundary", permissionsBoundaryArn(name));
  PermissionsBoundary.of(stack.node.root).apply(boundary);
  return true;
}
