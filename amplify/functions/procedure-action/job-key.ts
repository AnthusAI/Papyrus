/** Runs of `job:` keys are started through the staff door only (src/papyrus_content/door_ops/jobs.py), so no registered procedure may look like one. */
export function refuseJobKey(procedureKey: unknown): void {
  if (String(procedureKey ?? "").trim().toLowerCase().startsWith("job:")) {
    throw new Error("A procedure key that starts with job: is reserved for jobs, which are started through the staff door.");
  }
}
