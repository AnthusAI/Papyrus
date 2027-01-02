import assert from "node:assert/strict";
import test from "node:test";
import { refuseJobKey } from "./job-key";

test("a procedure may not be saved or started under a job's key", () => {
  for (const key of ["job:catch-up", "job:", "JOB:catch-up", "  job:catch-up"]) assert.throws(() => refuseJobKey(key), /reserved for jobs/, key);
});

test("other keys, and a key that only contains the prefix, are left alone", () => {
  for (const key of ["ruling_finish", "my-job:catch-up", "jobs", null, undefined]) refuseJobKey(key);
});
