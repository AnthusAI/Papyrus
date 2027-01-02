import { defineFunction } from "@aws-amplify/backend";
import { Duration } from "aws-cdk-lib";
import { Architecture, Function, Runtime } from "aws-cdk-lib/aws-lambda";
import { Construct } from "constructs";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { isPackageMode, pythonLambdaCode } from "../shared/python-bundle";

const dirname = path.dirname(fileURLToPath(import.meta.url));
// Repo root in a checkout, package root when installed from npm.
const projectRoot = path.resolve(dirname, "../../..");

const functionDirectory = path.dirname(fileURLToPath(import.meta.url));

/** The token counter's library (`tokens.py` fails without it; there is no approximate count). `requirements.txt` is the same list. */
export const knowledgeQueryRequirements = ["tiktoken>=0.12.0,<0.13.0"];

/** Where the bundle holds the vendored tiktoken encoding files: inside the `papyrus_knowledge_query` package, so a checkout bundle and a package-mode bundle both carry them. */
export const TIKTOKEN_CACHE_DIR = "/var/task/papyrus_knowledge_query/tiktoken_cache";

function installRequirements(outputDir: string): void {
  execFileSync(
    "python3",
    [
      "-m", "pip", "install", "-r", path.join(functionDirectory, "requirements.txt"), "-t", outputDir, "--no-cache-dir",
      "--platform", "manylinux2014_aarch64", "--platform", "manylinux_2_28_aarch64", "--implementation", "cp", "--python-version", "3.12",
      "--only-binary=:all:", "--ignore-requires-python",
    ],
    { stdio: "inherit" },
  );
}

function storageBucketName(): string {
  if (process.env.PAPYRUS_STORAGE_BUCKET_NAME) return process.env.PAPYRUS_STORAGE_BUCKET_NAME;

  // Publication repo root (cwd) in package mode; repo root in a checkout.
  const outputsPath = path.join(isPackageMode() ? process.cwd() : projectRoot, "amplify_outputs.json");
  if (!fs.existsSync(outputsPath)) return "";

  try {
    const outputs = JSON.parse(fs.readFileSync(outputsPath, "utf8")) as {
      storage?: { bucket_name?: string };
    };
    return outputs.storage?.bucket_name ?? "";
  } catch {
    return "";
  }
}

export const knowledgeQuery = defineFunction(
  (scope: Construct) => {
    return new Function(scope, "papyrus-knowledge-query", {
      runtime: Runtime.PYTHON_3_12,
      architecture: Architecture.ARM_64,
      handler: "handler.handler",
      timeout: Duration.seconds(300),
      memorySize: 512,
      environment: {
        PAPYRUS_STORAGE_BUCKET_NAME: storageBucketName(),
        // tiktoken reads its encoding from this directory and never downloads it: the Lambda has the file in its bundle.
        TIKTOKEN_CACHE_DIR,
      },
      code: pythonLambdaCode(
        {
          functionDir: "knowledge-query",
          modules: ["papyrus_knowledge_query", "papyrus_cost_usage"],
          requirements: knowledgeQueryRequirements,
          noDeps: true,
          manylinux228: true,
          checkoutExtras: installRequirements,
        },
        [
          "bash",
          "-c",
          [
            "set -euo pipefail",
            "mkdir -p /asset-output/papyrus_knowledge_query",
            "cp amplify/functions/knowledge-query/handler.py /asset-output/handler.py",
            "cp -R src/papyrus_knowledge_query/. /asset-output/papyrus_knowledge_query/",
            "mkdir -p /asset-output/papyrus_cost_usage",
            "cp -R src/papyrus_cost_usage/. /asset-output/papyrus_cost_usage/",
            "python3 -m pip install -r amplify/functions/knowledge-query/requirements.txt -t /asset-output --no-cache-dir",
          ].join(" && "),
        ],
      ),
    });
  },
  { resourceGroupName: "data" },
);
