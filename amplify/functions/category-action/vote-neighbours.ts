import { InvokeCommand, LambdaClient } from "@aws-sdk/client-lambda";

/**
 * The neighbourhood a person's accept or reject records on the Reference (docs/reference-auto-section.md, "Neighbour numbers on a vote"): the highest similarity to an
 * accepted and to a rejected Reference, the similarity-weighted accepted share of the nearest decided ones, and the Cyclotron's confidence at that moment, so that
 * whether neighbours predict an editor's decision can be backtested later from what was known when the vote was cast. The vectors are the site's, the lookup is
 * the content-actions function's (it holds the index and its grants), and the numbers are computed once, here, as the vote is recorded.
 *
 * A lookup that cannot answer records `available: false` with the reason. It never throws and never holds the vote past `NEIGHBOUR_LOOKUP_BUDGET_MS`.
 */
export const VOTE_NEIGHBOURS_SCHEMA = "reference-vote-neighbours/v1";
/** The longest the vote waits for the lookup: a latency budget (the function's own limit is 15 s), not a measured quantity. */
export const NEIGHBOUR_LOOKUP_BUDGET_MS = 4000;

export type AskNeighbours = (request: Record<string, unknown>) => Promise<unknown>;

export type VoteNeighbourInput = {
  lineageId: string;
  corpusId: string | null;
  tenantId: string | null;
  /** The Reference's `predictedAcceptProbability` when the vote was cast, and when the Cyclotron decided it. */
  confidence: number | null;
  confidenceDecidedAt: string | null;
  ask: AskNeighbours | null;
  now?: string;
};

export function votesRecordNeighbours(action: string, actorKind: string): boolean {
  return (action === "accept" || action === "reject") && actorKind === "human";
}

export async function voteNeighbourRecord(input: VoteNeighbourInput): Promise<Record<string, unknown>> {
  const computedAt = input.now ?? new Date().toISOString();
  const confidence = typeof input.confidence === "number" && Number.isFinite(input.confidence) ? input.confidence : null;
  const known = { cyclotronConfidence: confidence, cyclotronConfidenceDecidedAt: input.confidenceDecidedAt };
  const missing = (code: string, reason: string) => ({ schema: VOTE_NEIGHBOURS_SCHEMA, available: false, code, reason, computedAt, ...known });
  if (!input.ask) return missing("no_index", "this site has no function to ask for neighbours");
  try {
    const answer = (await input.ask({
      kind: "vote",
      lineageId: input.lineageId,
      corpusId: input.corpusId,
      ...(input.tenantId ? { tenantId: input.tenantId } : {}),
    })) as { ok?: boolean; numbers?: Record<string, unknown>; errors?: { message?: string }[] } | null;
    if (!answer?.ok || !answer.numbers) return missing("no_index", answer?.errors?.[0]?.message ?? "the site gave no neighbours");
    return { ...answer.numbers, ...known };
  } catch (error) {
    return missing("lookup_failed", `the neighbour lookup failed (${error instanceof Error ? error.name : "error"})`);
  }
}

/** Asks the site's content-actions function directly, waiting at most the budget. No function configured: nothing to ask. */
export function contentActionsNeighbourAsk(functionName: string | undefined): AskNeighbours | null {
  const name = (functionName ?? "").trim();
  if (!name) return null;
  const lambda = new LambdaClient({});
  return async (request) => {
    const response = await lambda.send(
      new InvokeCommand({
        FunctionName: name,
        InvocationType: "RequestResponse",
        Payload: new TextEncoder().encode(JSON.stringify({ referenceNeighbours: request })),
      }),
      { abortSignal: AbortSignal.timeout(NEIGHBOUR_LOOKUP_BUDGET_MS) },
    );
    if (response.FunctionError) throw new Error("the function failed");
    return JSON.parse(new TextDecoder().decode(response.Payload));
  };
}
