import { defineFunction } from "@aws-amplify/backend";
import { Duration } from "aws-cdk-lib";
import { Architecture, Function, Runtime } from "aws-cdk-lib/aws-lambda";
import type { Construct } from "constructs";
import { pythonLambdaCode } from "../functions/shared/python-bundle";

/** AppSync gives a resolver 30 seconds. */
export const DOOR_TIMEOUT_SECONDS = 25;

/**
 * One function per door, so that a right the admin door is given is never held by a function an editor can call.
 * stdlib plus the runtime's boto3: the bundle is `papyrus_content` and nothing else.
 */
function doorFunction(functionDir: string) {
  return defineFunction(
    (scope: Construct) =>
      new Function(scope, `papyrus-${functionDir}`, {
        runtime: Runtime.PYTHON_3_12,
        architecture: Architecture.ARM_64,
        handler: "handler.handler",
        timeout: Duration.seconds(DOOR_TIMEOUT_SECONDS),
        memorySize: 256,
        code: pythonLambdaCode({ functionDir, modules: ["papyrus_content"], noDeps: true }, [
          "bash",
          "-c",
          [
            "set -euo pipefail",
            "mkdir -p /asset-output/papyrus_content",
            `cp amplify/functions/${functionDir}/handler.py /asset-output/handler.py`,
            "cp -R src/papyrus_content/. /asset-output/papyrus_content/",
          ].join(" && "),
        ]),
      }),
    { resourceGroupName: "data" },
  );
}

export const staffOperations = doorFunction("staff-operations");
export const adminOperations = doorFunction("admin-operations");
