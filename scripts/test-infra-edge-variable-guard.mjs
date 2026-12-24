import assert from "node:assert/strict";
import { assertEdgeDistributionArnKept } from "../packages/papyrus/src/edge-variable-guard.mjs";

const existingArn = "arn:aws:cloudfront::111122223333:distribution/E1PTZ8B9ZF9GCU";
const appId = "d123example";
const branchName = "main";
const branchHolding = (value) => ({ readBranchVariable: ({ appId: askedApp, branchName: askedBranch }) => {
  assert.equal(askedApp, appId);
  assert.equal(askedBranch, branchName);
  return value;
} });

assert.throws(
  () => assertEdgeDistributionArnKept({ environment: {}, ...branchHolding(existingArn), appId, branchName }),
  (error) => /would remove PAPYRUS_EDGE_DISTRIBUTION_ARN from d123example\/main/.test(error.message)
    && error.message.includes(existingArn)
    && /--allow-edge-distribution-removal/.test(error.message)
    && /nothing was deployed/.test(error.message),
  "a deploy without the variable stops when the branch has it, naming the variable, the value and the flag",
);
assert.throws(() => assertEdgeDistributionArnKept({ environment: { PAPYRUS_EDGE_DISTRIBUTION_ARN: "   " }, ...branchHolding(existingArn), appId, branchName }), /would remove/, "a blank variable counts as missing");

assert.doesNotThrow(() => assertEdgeDistributionArnKept({ environment: { PAPYRUS_EDGE_DISTRIBUTION_ARN: existingArn }, ...branchHolding(existingArn), appId, branchName }), "a deploy that carries it through goes ahead");
assert.doesNotThrow(() => assertEdgeDistributionArnKept({ environment: {}, ...branchHolding(existingArn), removalIsMeant: true, appId, branchName }), "the flag says the removal is meant");
assert.doesNotThrow(() => assertEdgeDistributionArnKept({ environment: {}, ...branchHolding(undefined), appId, branchName }), "a branch without the variable loses nothing");
assert.doesNotThrow(() => assertEdgeDistributionArnKept({ environment: {}, ...branchHolding(""), appId, branchName }), "an empty branch value loses nothing");

let askedForBranch = false;
assert.doesNotThrow(() => assertEdgeDistributionArnKept({ environment: { PAPYRUS_EDGE_DISTRIBUTION_ARN: existingArn }, readBranchVariable: () => { askedForBranch = true; }, appId, branchName }));
assert.equal(askedForBranch, false, "nothing is read when the variable is carried");

const logged = [];
const originalLog = console.log;
console.log = (message) => logged.push(message);
try {
  assert.doesNotThrow(() => assertEdgeDistributionArnKept({ environment: {}, readBranchVariable: () => { throw new Error("AccessDenied"); }, appId, branchName }), "a branch that cannot be read does not block the deploy");
} finally {
  console.log = originalLog;
}
assert.match(logged.join("\n"), /could not read PAPYRUS_EDGE_DISTRIBUTION_ARN on d123example\/main \(AccessDenied\)/, "but says so");
console.log("edge variable guard ok");
