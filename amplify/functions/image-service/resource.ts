import { defineFunction } from "@aws-amplify/backend";
import { Duration } from "aws-cdk-lib";
import { Architecture, Function, Runtime } from "aws-cdk-lib/aws-lambda";
import type { Construct } from "constructs";
import { execSync } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { contentActionsRequirements } from "../content-actions/resource";
import { pythonLambdaCode, type SiteBundleFile } from "../shared/python-bundle";

const dirname = path.dirname(fileURLToPath(import.meta.url));
const projectRoot = path.resolve(dirname, "../../..");

/**
 * What the bundle carries beside `papyrus_content` (`requirements.txt` is the same list). PyYAML is read by a Story's front matter (a correction checks its words against the Story) and by the
 * relation types the writer of a Delivery's relations reads (a correction's `supersedes`); the announcements write door serves both. `announcements/write_door_bundle_test.py` holds the door's operations to this list.
 * Putting a picture on a Story (PPY-c0f89e) saves the Story's next version, which derives the body with the Markus library, and Pillow reads a picture the function fetched from a web address (PPY-24a00d), so the function carries what the stories commands' function carries: one
 * list, `contentActionsRequirements`, never a second copy of it.
 */
export const imageServiceRequirements = contentActionsRequirements;

function installCheckoutRequirements(outputDir: string): void {
  execSync(
    `python3 -m pip install -r "${path.join(projectRoot, "amplify/functions/image-service/requirements.txt")}" -t "${outputDir}" --no-cache-dir --platform manylinux2014_aarch64 --implementation cp --python-version 3.12 --only-binary=:all: --ignore-requires-python`,
    { cwd: projectRoot, stdio: "inherit" },
  );
}

/** AppSync gives a resolver 30 seconds; a profile read or save is a handful of small index reads and one write. */
export const IMAGE_SERVICE_TIMEOUT_SECONDS = 25;

/**
 * Memory is set by the largest picture the function decodes after fetching it from a web address, not by its other work: decoded pixels cost about 18 MB for each megapixel, and the limit is 100
 * megapixels (`src/papyrus_content/picture_limits.py`, measured with the renditions function), so about 1.8 GB. The same 3,008 MB as the renditions function leaves the function a third spare.
 * Memory is billed for the time used, so the other operations cost what they did.
 */
export const IMAGE_SERVICE_MEMORY_MB = 3008;

let siteFilesForNextImageServiceBundle: SiteBundleFile[] | undefined;

/** The site files the next image-service bundle holds: the site's URL settings (`papyrus_environment.json`), which the backend sets before the function is built. */
export function setSiteFilesForImageServiceBundle(siteFiles: SiteBundleFile[] | undefined): void {
  siteFilesForNextImageServiceBundle = siteFiles;
}

/** The standard library, the runtime's boto3 and the requirements above, with `papyrus_content`. */
export const imageService = defineFunction(
  (scope: Construct) =>
    new Function(scope, "papyrus-image-service", {
      runtime: Runtime.PYTHON_3_12,
      architecture: Architecture.ARM_64,
      handler: "handler.handler",
      timeout: Duration.seconds(IMAGE_SERVICE_TIMEOUT_SECONDS),
      memorySize: IMAGE_SERVICE_MEMORY_MB,
      code: pythonLambdaCode(
        { functionDir: "image-service", modules: ["papyrus_content"], requirements: imageServiceRequirements, noDeps: true, checkoutExtras: installCheckoutRequirements, ...(siteFilesForNextImageServiceBundle !== undefined ? { siteFiles: siteFilesForNextImageServiceBundle } : {}) },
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
