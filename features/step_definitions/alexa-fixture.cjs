const { performance } = require("node:perf_hooks");
const { runOwned } = require("../../scripts/ci-owned-process.cjs");

// Leave time for owned-group termination before Cucumber rejects the step.
const stepDeadline = () => performance.now() + 119_000;
module.exports = { runOwned, stepDeadline };
