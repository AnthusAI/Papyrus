import { Duration, type Stack } from "aws-cdk-lib";
import { Rule, RuleTargetInput, Schedule } from "aws-cdk-lib/aws-events";
import { LambdaFunction as LambdaFunctionTarget } from "aws-cdk-lib/aws-events-targets";
import { Effect, PolicyStatement } from "aws-cdk-lib/aws-iam";
import type { IFunction } from "aws-cdk-lib/aws-lambda";

/** How often the content-actions function sweeps shared draft pages. A page outlives its expiry by at most one interval plus the sweep itself (docs/story-share-links.md). */
export const DRAFT_SWEEP_MINUTES = 5;

export const DRAFT_SWEEP_TASK = { projectionTask: { task: "draft-sweep" } } as const;

/**
 * Removes the static pages of share links that expired or ended, and draws again the links that follow a Story whose newest version is not on the page yet. S3 lifecycle rules cannot do this:
 * they expire by object age in whole days, and a redrawn page would start its age again. The sweep runs inside the function under the projection lease, like every other write to the site bucket.
 */
export function addDraftSweepSchedule(stack: Stack, contentActions: IFunction): Rule {
  return new Rule(stack, "ShareDraftSweep", {
    description: "Removes expired or ended shared-draft pages from the site and refreshes the ones behind their Story.",
    schedule: Schedule.rate(Duration.minutes(DRAFT_SWEEP_MINUTES)),
    targets: [new LambdaFunctionTarget(contentActions, { event: RuleTargetInput.fromObject(DRAFT_SWEEP_TASK), retryAttempts: 0 })],
  });
}

/** A static draft page carries its own copies of the Story's uploaded pictures, so the function reads (never writes) the media store's `media/*`. */
export function grantDraftMediaRead(contentActions: { addToRolePolicy: (statement: PolicyStatement) => unknown }, mediaObjectArn: string): void {
  contentActions.addToRolePolicy(new PolicyStatement({ effect: Effect.ALLOW, actions: ["s3:GetObject"], resources: [mediaObjectArn] }));
}
