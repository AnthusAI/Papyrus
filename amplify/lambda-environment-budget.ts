import { Stack } from "aws-cdk-lib";
import { CfnFunction } from "aws-cdk-lib/aws-lambda";
import type { IConstruct } from "constructs";

/**
 * Lambda refuses a function whose environment variables (every name and value, in bytes) total more than 4 KB, and it says so only
 * at deploy, minutes into an Amplify build, after which the stack rolls back (Shipped on Papyrus 6.1.2: content-actions measured
 * 4,176 bytes). This check runs at synth instead: every function in the app must fit a budget that leaves room below the cap for
 * the values CloudFormation fills in at deploy (names, ARNs, URLs), which synth can only estimate.
 *
 * Structured settings never belong in a function's environment: bundle them with the code (content-actions reads
 * `papyrus_settings.json`, written from each plugin's `contentActionsSettings`; the newsletter, notifications and image-service functions load
 * `papyrus_environment.json` into their environment at start). The environment keeps names and ids.
 */
export const LAMBDA_ENVIRONMENT_LIMIT_BYTES = 4096;
/**
 * The synth estimate that function may reach. Measured 2026-12-23: Shipped's content-actions estimated about 3,600 bytes at synth (Papyrus 6.45.0) and measures 2,972 deployed
 * (3,080 with the one variable 6.45.0 adds), so the estimate runs about 17 percent high; 3,800 estimated is about 3,250 deployed, 20 percent under Lambda's 4,096.
 */
export const LAMBDA_ENVIRONMENT_BUDGET_BYTES = 3800;

/**
 * What a value CloudFormation resolves at deploy is taken to weigh, set from the deployed Papyrus sites (December 2026): an ARN is
 * 100 to 180 bytes, a queue or GraphQL URL about 90 to 130, a generated bucket, table, function or client name 20 to 120, and an
 * Amplify Data table name split out of its ARN (`<Model>-<apiId>-NONE`) 35 to 50. Calibrated so that the estimate for Shipped's
 * content-actions on Papyrus 6.1.2 is within a few percent of the 4,176 bytes Lambda measured; the deployed size is what
 * `aws lambda get-function-configuration` returns.
 */
export const DEPLOY_VALUE_ESTIMATE_BYTES = { arn: 160, url: 130, name: 90, modelTableName: 50 } as const;

const PSEUDO_PARAMETER_BYTES: Record<string, number> = {
  "AWS::Region": 9,
  "AWS::AccountId": 12,
  "AWS::Partition": 3,
  "AWS::URLSuffix": 13,
  "AWS::StackName": 128,
  "AWS::StackId": 160,
};

/** A logical id or nested-stack parameter without CDK's hash and `Ref` suffix: `...DeadLetterQueue89630E61Ref` is `...DeadLetterQueue`. */
function baseIdentifier(identifier: string): string {
  return identifier.replace(/Ref$/, "").replace(/[0-9A-F]{8}$/, "");
}

function estimateFromIdentifier(identifier: string): number {
  const base = baseIdentifier(identifier);
  if (/arn$/i.test(base)) return DEPLOY_VALUE_ESTIMATE_BYTES.arn;
  if (/(url|endpoint|queue)$/i.test(base)) return DEPLOY_VALUE_ESTIMATE_BYTES.url;
  return DEPLOY_VALUE_ESTIMATE_BYTES.name;
}

/** The size in bytes of one resolved environment value: exact for text, estimated for a value CloudFormation fills in. */
export function estimateValueBytes(value: unknown): { bytes: number; estimated: boolean } {
  if (typeof value === "string") return { bytes: Buffer.byteLength(value, "utf8"), estimated: false };
  if (typeof value === "number" || typeof value === "boolean") return { bytes: Buffer.byteLength(String(value), "utf8"), estimated: false };
  if (value && typeof value === "object") {
    const intrinsic = value as Record<string, unknown>;
    if (typeof intrinsic.Ref === "string") {
      return { bytes: PSEUDO_PARAMETER_BYTES[intrinsic.Ref] ?? estimateFromIdentifier(intrinsic.Ref), estimated: true };
    }
    const getAtt = intrinsic["Fn::GetAtt"];
    if (Array.isArray(getAtt)) return { bytes: estimateFromIdentifier(String(getAtt[getAtt.length - 1] ?? "")), estimated: true };
    const join = intrinsic["Fn::Join"];
    if (Array.isArray(join) && Array.isArray(join[1])) {
      const separator = typeof join[0] === "string" ? join[0] : "";
      const parts = (join[1] as unknown[]).map(estimateValueBytes);
      return {
        bytes: parts.reduce((sum, part) => sum + part.bytes, 0) + Buffer.byteLength(separator, "utf8") * Math.max(parts.length - 1, 0),
        estimated: parts.some((part) => part.estimated),
      };
    }
    // A piece split out of a value: Amplify Data writes a model table's name as the last part of its ARN.
    if (Array.isArray(intrinsic["Fn::Select"])) return { bytes: DEPLOY_VALUE_ESTIMATE_BYTES.modelTableName, estimated: true };
    // Fn::Sub, Fn::ImportValue and anything else: a deploy-time value of unknown kind.
    return { bytes: DEPLOY_VALUE_ESTIMATE_BYTES.arn, estimated: true };
  }
  return { bytes: 0, estimated: false };
}

export type EnvironmentEntry = { name: string; bytes: number; estimated: boolean };
export type EnvironmentSize = { total: number; entries: EnvironmentEntry[] };

/** Every variable's name plus value in bytes, largest first, and their total: what Lambda measures against its 4 KB. */
export function environmentSize(variables: Record<string, unknown>): EnvironmentSize {
  const entries = Object.entries(variables).map(([name, value]) => {
    const size = estimateValueBytes(value);
    return { name, bytes: Buffer.byteLength(name, "utf8") + size.bytes, estimated: size.estimated };
  });
  entries.sort((left, right) => right.bytes - left.bytes || left.name.localeCompare(right.name));
  return { total: entries.reduce((sum, entry) => sum + entry.bytes, 0), entries };
}

/**
 * The variables as the template will hold them. The rendered resource, not `fn.environment`: Amplify sets a provided function's
 * variables as a property override (with its own AMPLIFY_SSM_ENV_CONFIG and the storage bucket names), which only the rendering merges in.
 */
function functionVariables(fn: CfnFunction): Record<string, unknown> {
  const rendered = Stack.of(fn).resolve(fn._toCloudFormation()) as { Resources?: Record<string, { Properties?: { Environment?: { Variables?: Record<string, unknown> } } }> };
  const resource = Object.values(rendered.Resources ?? {})[0];
  return resource?.Properties?.Environment?.Variables ?? {};
}

/** The functions in `root`'s tree whose environment is over `budget`, as readable errors that name each variable and its size. */
export function lambdaEnvironmentBudgetErrors(root: IConstruct, budget: number = LAMBDA_ENVIRONMENT_BUDGET_BYTES): string[] {
  const errors: string[] = [];
  for (const node of root.node.findAll()) {
    if (!(node instanceof CfnFunction)) continue;
    const size = environmentSize(functionVariables(node));
    if (size.total <= budget) continue;
    const listing = size.entries.map((entry) => `${entry.name} ${entry.bytes}${entry.estimated ? " (estimated)" : ""}`).join(", ");
    errors.push(
      `The Lambda function ${node.node.path} has environment variables of about ${size.total} bytes, over the ${budget}-byte budget ` +
      `(Lambda refuses more than ${LAMBDA_ENVIRONMENT_LIMIT_BYTES} at deploy). Move structured settings into the function's bundle ` +
      `(a plugin's contentActionsSettings, or papyrus_environment.json: amplify/functions/shared/bundled-environment.ts) and keep only names and ids in the environment. Variables, largest first: ${listing}.`,
    );
  }
  return errors;
}

/** Fails synthesis of `scope`'s app when any function's environment is over the budget. */
export function addLambdaEnvironmentBudgetCheck(scope: IConstruct, budget: number = LAMBDA_ENVIRONMENT_BUDGET_BYTES): void {
  scope.node.addValidation({ validate: () => lambdaEnvironmentBudgetErrors(scope.node.root, budget) });
}
