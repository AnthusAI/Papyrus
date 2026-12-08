import { PolicyStatement } from 'aws-cdk-lib/aws-iam';
import type { ITable } from 'aws-cdk-lib/aws-dynamodb';
import type { Function as LambdaFunction } from 'aws-cdk-lib/aws-lambda';

/**
 * A hosted-MCP Reference decision commits in one transaction that also checks no newer version of the lineage exists
 * (`amplify/functions/category-action/reference-lineage-guard.ts`). The function gets the table name and only the two
 * transactional actions, and only inside TransactWriteItems.
 */
export function wireMcpReferenceDecisionTable(fn: Pick<LambdaFunction, 'addEnvironment' | 'addToRolePolicy'>, tables: { Reference?: ITable }): void {
  const reference = tables.Reference;
  if (!reference) throw new Error('MCP Reference decisions need the Reference table.');
  fn.addEnvironment('PAPYRUS_REFERENCE_TABLE', reference.tableName);
  fn.addToRolePolicy(new PolicyStatement({
    actions: ['dynamodb:UpdateItem', 'dynamodb:ConditionCheckItem'], resources: [reference.tableArn],
    conditions: { 'ForAnyValue:StringEquals': { 'dynamodb:EnclosingOperation': ['TransactWriteItems'] } },
  }));
}
