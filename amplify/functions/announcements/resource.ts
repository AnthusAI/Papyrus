import { defineFunction } from "@aws-amplify/backend";
import { Duration } from "aws-cdk-lib";
import { Architecture, Function, Runtime } from "aws-cdk-lib/aws-lambda";
import type { Construct } from "constructs";
import { execFileSync } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { pythonLambdaCode } from "../shared/python-bundle";
import { CADUCUS_REQUIREMENT } from "../shared/caducus-requirement";

const functionDirectory = path.dirname(fileURLToPath(import.meta.url));

/**
 * What the bundle carries beside `papyrus_content` (`requirements.txt` is the same list). Caducus is here because this function answers `announcementsXStatus`, whose `capabilities`
 * are read from the Caducus installed in the function that answers: it must be the sender's own release, pinned in one place with the notifications functions (PPY-dc0ae8).
 * `caducus_requirement_test.py` holds the file, the pin and the bundle to one another.
 */
export const announcementsRequirements = [CADUCUS_REQUIREMENT];

function installCheckoutRequirements(outputDir: string): void {
  // Same wheels and platform as the other Python functions: a Lambda on arm64 with CPython 3.12.
  execFileSync(
    "python3",
    [
      "-m", "pip", "install", "-r", path.join(functionDirectory, "requirements.txt"), "-t", outputDir, "--no-cache-dir",
      "--platform", "manylinux2014_aarch64", "--implementation", "cp", "--python-version", "3.12", "--only-binary=:all:", "--ignore-requires-python",
    ],
    { stdio: "inherit" },
  );
}

/** AppSync gives a resolver 30 seconds. A refresh waits for another refresh's lease for at most that long. */
export const ANNOUNCEMENTS_TIMEOUT_SECONDS = 28;

/** The standard library, the runtime's boto3 and the sender's Caducus, with `papyrus_content`: nothing else is in the bundle. */
export const announcements = defineFunction(
  (scope: Construct) =>
    new Function(scope, "papyrus-announcements", {
      runtime: Runtime.PYTHON_3_12,
      architecture: Architecture.ARM_64,
      handler: "handler.handler",
      timeout: Duration.seconds(ANNOUNCEMENTS_TIMEOUT_SECONDS),
      memorySize: 256,
      code: pythonLambdaCode(
        { functionDir: "announcements", modules: ["papyrus_content"], requirements: announcementsRequirements, noDeps: true, checkoutExtras: installCheckoutRequirements },
        [
          "bash",
          "-c",
          [
            "set -euo pipefail",
            "mkdir -p /asset-output/papyrus_content",
            "cp amplify/functions/announcements/handler.py /asset-output/handler.py",
            "cp -R src/papyrus_content/. /asset-output/papyrus_content/",
            "python3 -m pip install -r amplify/functions/announcements/requirements.txt -t /asset-output --no-cache-dir",
          ].join(" && "),
        ],
      ),
    }),
  { resourceGroupName: "data" },
);
