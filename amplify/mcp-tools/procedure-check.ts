import type { Function as LambdaFunction } from "aws-cdk-lib/aws-lambda";
import { PROCEDURE_RUNNER_FUNCTION_NAME } from "../agents/wake-queue";

export const PROCEDURE_CHECKER_FUNCTION = "PAPYRUS_PROCEDURE_CHECKER_FUNCTION";
export const PROCEDURE_CHECK_ALIAS = "check";

/**
 * Names the function that checks a Tactus file for `papyrus procedures register` over the connector (`papyrus_content/procedure_source_check.py`): the procedure runner, under the
 * alias where it does nothing but check. This grants nothing. Until the tools function may invoke that alias, the command answers that the check is not available.
 */
export function nameProcedureChecker(tools: LambdaFunction): void {
  tools.addEnvironment(PROCEDURE_CHECKER_FUNCTION, `${PROCEDURE_RUNNER_FUNCTION_NAME}:${PROCEDURE_CHECK_ALIAS}`);
}
