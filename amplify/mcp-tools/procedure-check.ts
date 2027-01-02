import { Stack } from "aws-cdk-lib";
import { PolicyStatement } from "aws-cdk-lib/aws-iam";
import type { Function as LambdaFunction } from "aws-cdk-lib/aws-lambda";
import { PROCEDURE_RUNNER_FUNCTION_NAME } from "../agents/wake-queue";

export const PROCEDURE_CHECKER_FUNCTION = "PAPYRUS_PROCEDURE_CHECKER_FUNCTION";
export const PROCEDURE_CHECK_ALIAS = "check";

/**
 * Lets the tools function have a Tactus file checked for `papyrus procedures register` over the connector (`papyrus_content/procedure_source_check.py`). The one permission is to invoke the
 * procedure runner under the alias where it does nothing but check: never the function itself, whose unqualified name and `$LATEST` run a site's wakes.
 */
export function allowProcedureChecking(tools: LambdaFunction): void {
  const checker = `${PROCEDURE_RUNNER_FUNCTION_NAME}:${PROCEDURE_CHECK_ALIAS}`;
  tools.addToRolePolicy(new PolicyStatement({
    sid: "CheckProcedureSource",
    actions: ["lambda:InvokeFunction"],
    resources: [`arn:${Stack.of(tools).partition}:lambda:${Stack.of(tools).region}:${Stack.of(tools).account}:function:${checker}`],
  }));
  tools.addEnvironment(PROCEDURE_CHECKER_FUNCTION, checker);
}
