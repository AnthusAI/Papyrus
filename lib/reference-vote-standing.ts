/** Whose vote a Reference's latest vote is. The rule matches `reference_vote.py`, which decides what the Cyclotron learns from. */

/** The instruction behind a vote an agent relayed under a delegation the person granted. */
export type DelegatedInstruction = { delegationId: string; relayedBy: string; instruction: string }

/** The person an agent says asked for a vote, and their words. Both are optional records; with both, the vote counts as that person's. */
export type RecordedInstruction = { onInstructionOf: string | null; instruction: string | null; relayedBy: string | null }

/** The person whose own signed-in session an agent worked in when it voted: the agent decides for that person (Ryan, 2026-12-23). */
export type SignedInSession = { signedInAs: string; signedInLabel: string | null; relayedBy: string | null }

const LONGEST_RECORDED_INSTRUCTION = 2000

/** The site's own note for a vote cast in a person's signed-in session (`withViaNote` in category-action): how a vote recorded before `signedInAs` was stored is recognised. */
const SIGNED_IN_AGENT_LABEL = /^(\S.*?) via signed-in(?: \([^()]*\))?$/

const writtenText = (value: unknown): string | null => (typeof value === "string" && value.trim() ? value.trim() : null)

export function recordedInstructionFromArguments(
  given: { onInstructionOf?: string | null; quote?: string | null; agentLabel?: string | null },
): RecordedInstruction | null {
  const onInstructionOf = writtenText(given.onInstructionOf)
  const instruction = writtenText(given.quote)?.slice(0, LONGEST_RECORDED_INSTRUCTION) ?? null
  return onInstructionOf || instruction ? { onInstructionOf, instruction, relayedBy: writtenText(given.agentLabel) } : null
}

function storedDelegation(value: unknown): Record<string, unknown> {
  if (typeof value !== "string") return value && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : {}
  try {
    const parsed: unknown = JSON.parse(value)
    return typeof parsed === "string" ? {} : storedDelegation(parsed)
  } catch {
    return {}
  }
}

/** Whether an agent's vote carries a named person's instruction: a delegation they granted, their name with their words, or their own signed-in session. */
export function instructionNamesAPerson(delegation: unknown): boolean {
  const recorded = storedDelegation(delegation)
  if (writtenText(recorded.delegationId) || writtenText(recorded.signedInAs)) return true
  return Boolean(writtenText(recorded.onInstructionOf) && (writtenText(recorded.instruction) || writtenText(recorded.quote)))
}

export function labelNamesASignedInSession(label: unknown): boolean {
  return typeof label === "string" && SIGNED_IN_AGENT_LABEL.test(label.trim())
}

/** A person's own vote, or an agent's on a named person's recorded instruction or in that person's own signed-in session. */
export function isPersonsVote(vote: { curationActorKind?: unknown; curationDelegation?: unknown; curationStatusUpdatedBy?: unknown }): boolean {
  if (vote.curationActorKind === "human") return true
  if (vote.curationActorKind !== "agent") return false
  return instructionNamesAPerson(vote.curationDelegation) || labelNamesASignedInSession(vote.curationStatusUpdatedBy)
}
