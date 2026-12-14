import assert from "node:assert/strict";
import { referenceVoteFields } from "../amplify/functions/shared/reference-curation-metadata";
import { VOTE_NEIGHBOURS_SCHEMA, voteNeighbourRecord, votesRecordNeighbours } from "../amplify/functions/category-action/vote-neighbours";

// Only a person's accept or reject records the neighbourhood: an agent's, a reopen and an archive do not.
assert.equal(votesRecordNeighbours("accept", "human"), true);
assert.equal(votesRecordNeighbours("reject", "human"), true);
assert.equal(votesRecordNeighbours("accept", "agent"), false);
assert.equal(votesRecordNeighbours("reopen", "human"), false);
assert.equal(votesRecordNeighbours("archive", "human"), false);

async function main() {
  const numbers = { schema: VOTE_NEIGHBOURS_SCHEMA, available: true, maxSimilarityAccepted: 0.81, maxSimilarityRejected: 0.4, knnAcceptedShare: 0.9, knnCount: 10 };
  const asked: Record<string, unknown>[] = [];
  const base = { lineageId: "lin-1", corpusId: "corpus-1", tenantId: null, confidence: 0.62, confidenceDecidedAt: "2026-12-13T00:00:00.000Z", now: "2026-12-13T01:00:00.000Z" };

  // The numbers the site's function answers with, plus the Cyclotron's confidence when the vote was cast; the request names the lineage and corpus and asks once.
  const recorded = await voteNeighbourRecord({ ...base, ask: async (request) => { asked.push(request); return { ok: true, numbers }; } });
  assert.deepEqual(asked, [{ kind: "vote", lineageId: "lin-1", corpusId: "corpus-1" }]);
  assert.equal(recorded.available, true);
  assert.equal(recorded.maxSimilarityAccepted, 0.81);
  assert.equal(recorded.cyclotronConfidence, 0.62);
  assert.equal(recorded.cyclotronConfidenceDecidedAt, "2026-12-13T00:00:00.000Z");

  // A lookup that fails, answers not-ok or has nothing to ask records that it was not available and why, keeps the confidence, and never throws.
  const failed = await voteNeighbourRecord({ ...base, ask: async () => { throw new Error("boom"); } });
  assert.equal(failed.available, false);
  assert.equal(failed.code, "lookup_failed");
  assert.equal(failed.cyclotronConfidence, 0.62);
  const refused = await voteNeighbourRecord({ ...base, ask: async () => ({ ok: false, errors: [{ message: "Neighbours need the knowledge index." }] }) });
  assert.equal(refused.available, false);
  assert.equal(refused.reason, "Neighbours need the knowledge index.");
  const none = await voteNeighbourRecord({ ...base, ask: null });
  assert.equal(none.available, false);
  assert.equal(none.code, "no_index");

  // The vote stores it as JSON beside the rest of the vote; a vote with none clears the last one's.
  assert.deepEqual(JSON.parse(String(referenceVoteFields({ actorKind: "human", neighbours: recorded }).curationNeighbours)), recorded);
  assert.equal(referenceVoteFields({ actorKind: "human" }).curationNeighbours, null);

  console.log("vote neighbours: ok");
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
