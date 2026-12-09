import { PolicyStatement } from "aws-cdk-lib/aws-iam";
import { RemovalPolicy } from "aws-cdk-lib";
import { AttributeType, BillingMode, type ITable, Table } from "aws-cdk-lib/aws-dynamodb";
import type { Function as LambdaFunction } from "aws-cdk-lib/aws-lambda";
import type { Construct } from "constructs";

/** Only the trusted editorial functions touch this table. A story's partition is derived from its authorized tenant and lineage. */
export function createStoryActivityTable(scope: Construct): Table {
  return new Table(scope, "StoryActivity", {
    partitionKey: { name: "storyKey", type: AttributeType.STRING },
    sortKey: { name: "eventKey", type: AttributeType.STRING },
    billingMode: BillingMode.PAY_PER_REQUEST,
    pointInTimeRecoverySpecification: { pointInTimeRecoveryEnabled: true },
    removalPolicy: RemovalPolicy.RETAIN,
  });
}

export function allowStoryActivityAppend(fn: LambdaFunction, table: ITable): void {
  fn.addEnvironment("PAPYRUS_STORY_ACTIVITY_TABLE", table.tableName);
  table.grant(fn, "dynamodb:PutItem");
}

/** A late child event can only read and drain receipts in the version-owner key space. */
export function allowStoryOwnerResolution(fn: LambdaFunction, table: ITable): void {
  fn.addToRolePolicy(new PolicyStatement({
    actions: ["dynamodb:GetItem", "dynamodb:Query", "dynamodb:DeleteItem"], resources: [table.tableArn],
    conditions: { "ForAllValues:StringLike": { "dynamodb:LeadingKeys": ["version-owner#*"] } },
  }));
}
