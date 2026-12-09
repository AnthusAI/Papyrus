import { defineFunction } from "@aws-amplify/backend";
import { Duration } from "aws-cdk-lib";
import { Architecture, Function, Runtime } from "aws-cdk-lib/aws-lambda";
import type { Construct } from "constructs";
import { execSync } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { pythonLambdaCode } from "../shared/python-bundle";

const dirname = path.dirname(fileURLToPath(import.meta.url));
const projectRoot = path.resolve(dirname, "../../..");

/**
 * What the bundle carries beside `papyrus_content` (`requirements.txt` is the same list). PyYAML is read by a Story's front matter (a correction checks its words against the Story) and by the
 * relation types the writer of a Delivery's relations reads (a correction's `supersedes`); the announcements write door serves both. `announcements/write_door_bundle_test.py` holds the door's operations to this list.
 */
export const imageServiceRequirements = ["PyYAML>=6.0.2,<7"];

function installCheckoutRequirements(outputDir: string): void {
  execSync(
    `python3 -m pip install -r "${path.join(projectRoot, "amplify/functions/image-service/requirements.txt")}" -t "${outputDir}" --no-cache-dir --platform manylinux2014_aarch64 --implementation cp --python-version 3.12 --only-binary=:all: --ignore-requires-python`,
    { cwd: projectRoot, stdio: "inherit" },
  );
}

/** AppSync gives a resolver 30 seconds; a profile read or save is a handful of small index reads and one write. */
export const IMAGE_SERVICE_TIMEOUT_SECONDS = 25;

/** The standard library, the runtime's boto3 and PyYAML, with `papyrus_content`: nothing else is in the bundle. */
export const imageService = defineFunction(
  (scope: Construct) =>
    new Function(scope, "papyrus-image-service", {
      runtime: Runtime.PYTHON_3_12,
      architecture: Architecture.ARM_64,
      handler: "handler.handler",
      timeout: Duration.seconds(IMAGE_SERVICE_TIMEOUT_SECONDS),
      memorySize: 256,
      code: pythonLambdaCode(
        { functionDir: "image-service", modules: ["papyrus_content"], requirements: imageServiceRequirements, noDeps: true, checkoutExtras: installCheckoutRequirements },
        [
          "bash",
          "-c",
          [
            "set -euo pipefail",
            "mkdir -p /asset-output/papyrus_content",
            "cp amplify/functions/image-service/handler.py /asset-output/handler.py",
            "cp -R src/papyrus_content/. /asset-output/papyrus_content/",
            "python3 -m pip install -r amplify/functions/image-service/requirements.txt -t /asset-output --no-cache-dir",
          ].join(" && "),
        ],
      ),
    }),
  { resourceGroupName: "data" },
);
