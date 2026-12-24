import { spawnSync } from "node:child_process";

export const EDGE_DISTRIBUTION_ARN_VARIABLE = "PAPYRUS_EDGE_DISTRIBUTION_ARN";
export const ALLOW_EDGE_REMOVAL_FLAG = "allow-edge-distribution-removal";

/**
 * A stack deploy rewrites a branch's whole variable list and carries PAPYRUS_EDGE_DISTRIBUTION_ARN through only from the
 * environment it runs in. A deploy from a shell without it would silently drop the variable, and the site's next backend
 * build would then have no distribution to purge. This stops that deploy, unless the removal is meant.
 */
export function assertEdgeDistributionArnKept({ environment = process.env, readBranchVariable, removalIsMeant = false, appId, branchName }) {
  const carried = String(environment[EDGE_DISTRIBUTION_ARN_VARIABLE] ?? "").trim();
  if (carried !== "" || removalIsMeant) return;
  let existing;
  try {
    existing = readBranchVariable({ appId, branchName });
  } catch (error) {
    console.log(`papyrus-infra deploy: could not read ${EDGE_DISTRIBUTION_ARN_VARIABLE} on ${appId}/${branchName} (${error instanceof Error ? error.message : error}), not checking that it is kept`);
    return;
  }
  if (existing === undefined || String(existing).trim() === "") return;
  throw new Error(
    `this deploy would remove ${EDGE_DISTRIBUTION_ARN_VARIABLE} from ${appId}/${branchName} (it is ${existing} there and not set in this environment). ` +
      `Without it the site's next backend build has no CloudFront distribution to purge. Export ${EDGE_DISTRIBUTION_ARN_VARIABLE}=${existing} and deploy again, ` +
      `or pass --${ALLOW_EDGE_REMOVAL_FLAG} if removing it is meant; nothing was deployed`,
  );
}

export function readBranchVariableFromAmplify({ appId, branchName }) {
  const completed = spawnSync(
    "aws",
    ["amplify", "get-branch", "--app-id", appId, "--branch-name", branchName, "--query", `branch.environmentVariables.${EDGE_DISTRIBUTION_ARN_VARIABLE}`, "--output", "text"],
    { encoding: "utf8" },
  );
  if (completed.error) throw new Error(`could not run the aws CLI: ${completed.error.message}`);
  if (completed.status !== 0) throw new Error(String(completed.stderr || completed.stdout).trim() || `aws exited with status ${completed.status}`);
  const value = completed.stdout.trim();
  return value === "" || value === "None" ? undefined : value;
}
