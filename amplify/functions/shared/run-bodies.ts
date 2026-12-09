import { putJsonModelPayload, readJsonModelPayload } from "./model-payloads";

/**
 * A run's bodies live in S3, not in the catalog (PPY-8b131e). A `ProcedureRun` row holds keys and short summaries; its input, normalized input, output and
 * error are one JSON file, the run's one `ModelAttachment` of owner kind `procedureRun` and role `run_body`. The Python side
 * (`src/papyrus_content/run_bodies.py`) writes the same attachment id, path and shape, so either side reads what the other stored.
 */
export const RUN_BODY_OWNER_KIND = "procedureRun";
export const RUN_BODY_ROLE = "run_body";
export const RUN_BODY_SORT_KEY = "body";
export const RUN_BODY_FILENAME = "run-body.json";
export const RUN_BODY_FIELDS = ["input", "normalizedInput", "output", "error"] as const;

export type RunBody = Record<(typeof RUN_BODY_FIELDS)[number], unknown>;
type PayloadClient = Parameters<typeof putJsonModelPayload>[0];

/** A run whose body attachment does not exist: it is never read as an empty body. */
export class RunBodyMissing extends Error {
  constructor(runId: string) {
    super(`run ${runId} has no stored body: its ${RUN_BODY_ROLE} attachment does not exist`);
    this.name = "RunBodyMissing";
  }
}

function whole(stored: Record<string, unknown> | null): RunBody {
  return Object.fromEntries(RUN_BODY_FIELDS.map((name) => [name, stored?.[name] ?? null])) as RunBody;
}

export async function readRunBody(client: PayloadClient, runId: string): Promise<RunBody> {
  const stored = await readJsonModelPayload(client, RUN_BODY_OWNER_KIND, runId, RUN_BODY_ROLE, RUN_BODY_SORT_KEY);
  if (!stored) throw new RunBodyMissing(runId);
  return whole(stored);
}

/** Stores the bodies given, keeping the ones not given (a run is started with its input and finished with its output or error). */
export async function writeRunBody(client: PayloadClient, runId: string, fields: Partial<RunBody>, now: string): Promise<RunBody> {
  const unknown = Object.keys(fields).filter((name) => !(RUN_BODY_FIELDS as readonly string[]).includes(name));
  if (unknown.length) throw new Error(`a run body holds ${RUN_BODY_FIELDS.join(", ")}; not ${unknown.join(", ")}`);
  const current = await readJsonModelPayload(client, RUN_BODY_OWNER_KIND, runId, RUN_BODY_ROLE, RUN_BODY_SORT_KEY);
  const body = whole({ ...(current ?? {}), ...fields });
  await putJsonModelPayload(
    client,
    { ownerKind: RUN_BODY_OWNER_KIND, ownerId: runId, ownerLineageId: runId },
    RUN_BODY_ROLE,
    RUN_BODY_SORT_KEY,
    body,
    { filename: RUN_BODY_FILENAME, now },
  );
  return body;
}
