import { defineFunction } from "@aws-amplify/backend";
import { Duration } from "aws-cdk-lib";
import { Architecture, Function, Runtime } from "aws-cdk-lib/aws-lambda";
import type { Construct } from "constructs";
import { pythonLambdaCode } from "../../../functions/shared/python-bundle";

/** AppSync gives a resolver 30 seconds; this function only forwards to the notifications email function, which sends one message in a few. */
export const NOTIFICATIONS_OPS_TIMEOUT_SECONDS = 25;

/**
 * The newsroom's notifications operation enters here because an Amplify custom operation needs an Amplify-defined function and the
 * notifications functions live in the plugin stack. It holds no data access: it may invoke that one function (wired in the plugin).
 */
export const notificationsOps = defineFunction(
  (scope: Construct) =>
    new Function(scope, "papyrus-notifications-ops", {
      runtime: Runtime.PYTHON_3_12,
      architecture: Architecture.ARM_64,
      handler: "handler.handler",
      timeout: Duration.seconds(NOTIFICATIONS_OPS_TIMEOUT_SECONDS),
      memorySize: 256,
      code: pythonLambdaCode(
        { functionDir: "../plugins/notifications/ops", modules: ["papyrus_content"], noDeps: true },
        [
          "bash",
          "-c",
          [
            "set -euo pipefail",
            "mkdir -p /asset-output/papyrus_content",
            "cp amplify/plugins/notifications/ops/handler.py /asset-output/handler.py",
            "cp -R src/papyrus_content/. /asset-output/papyrus_content/",
          ].join(" && "),
        ],
      ),
    }),
  { resourceGroupName: "data" },
);
