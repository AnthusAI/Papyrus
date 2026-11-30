import { Aws, type Stack } from "aws-cdk-lib";
import { ManagedPolicy, PermissionsBoundary } from "aws-cdk-lib/aws-iam";
import { POLICY_NAME_PATTERN } from "./site-config";

/**
 * Opt-in permissions boundary on the roles of a dedicated newsroom (story PPY-61e96f; docs/account-pipeline.md, "Narrowed execution policy").
 *
 * `aws.permissionsBoundaryName` in site.json names the boundary managed policy that the account's execution policy stack creates
 * (`<prefix>-boundary`). Every `AWS::IAM::Role` of the stack, whether L1, L2 or a raw custom resource provider role, then carries it, and the
 * app shell hands the same name to the Amplify build as `PAPYRUS_PERMISSIONS_BOUNDARY_NAME`, which the backend (amplify/permissions-boundary.ts,
 * a copy of this file: this package ships on its own) reads. Absent: nothing is added and the template is unchanged.
 *
 * The ARN is built from the partition and account pseudo parameters, so no account id is written in Git or in a template.
 */
export const PERMISSIONS_BOUNDARY_ENV = "PAPYRUS_PERMISSIONS_BOUNDARY_NAME";
export { POLICY_NAME_PATTERN };

export function permissionsBoundaryArn(name: string): string {
  return `arn:${Aws.PARTITION}:iam::${Aws.ACCOUNT_ID}:policy/${name}`;
}

export function addPermissionsBoundary(stack: Stack, name: string | undefined): void {
  if (name === undefined) return;
  if (!POLICY_NAME_PATTERN.test(name)) {
    throw new Error(`aws.permissionsBoundaryName ${JSON.stringify(name)} is not an IAM managed policy name (1 to 128 letters, digits and + = , . @ _ -).`);
  }
  PermissionsBoundary.of(stack).apply(ManagedPolicy.fromManagedPolicyArn(stack, "PapyrusPermissionsBoundary", permissionsBoundaryArn(name)));
}
