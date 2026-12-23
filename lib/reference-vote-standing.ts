/** Whose vote a Reference's latest vote is. The rule matches `reference_vote.py`, which decides what the Cyclotron learns from. */

/** The instruction behind a vote an agent relayed under a delegation the person granted. */
export type DelegatedInstruction = { delegationId: string; relayedBy: string; instruction: string }

/** The person an agent says asked for a vote, and their words. Both are optional records; with both, the vote counts as that person's. */
export type RecordedInstruction = { onInstructionOf: string | null; instruction: string | null; relayedBy: string | null }

const LONGEST_RECORDED_INSTRUCTION = 2000

const writtenText = (value: unknown): string | null => (typeof value === "string" && value.trim() ? value.trim() : null)

export function recordedInstructionFromArguments(
  given: { onInstructionOf?: string | null; quote?: string | null; agentLabel?: string | null },
): RecordedInstruction | null {
  const onInstructionOf = writtenText(given.onInstructionOf)
  const instruction = writtenText(given.quote)?.slice(0, LONGEST_RECORDED_INSTRUCTION) ?? null
  return onInstructionOf || instruction ? { onInstructionOf, instruction, relayedBy: writtenText(given.agentLabel) } : null
}

/** The recorded delegation. Papyrus 6.45.0 saved an agent's as JSON text inside JSON text, so both forms are read. */
export function storedDelegation(value: unknown): Record<string, unknown> {
  if (typeof value !== "string") return value && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : {}
  try {
    return storedDelegation(JSON.parse(value))
  } catch {
    return {}
  }
}

/** Whether an agent's vote carries a named person's instruction: a delegation they granted, or their name with their words. */
export function instructionNamesAPerson(delegation: unknown): boolean {
  const recorded = storedDelegation(delegation)
  if (writtenText(recorded.delegationId)) return true
  return Boolean(writtenText(recorded.onInstructionOf) && (writtenText(recorded.instruction) || writtenText(recorded.quote)))
}

/** A person's own vote, or an agent's on a named person's recorded instruction. */
export function isPersonsVote(vote: { curationActorKind?: unknown; curationDelegation?: unknown }): boolean {
  return vote.curationActorKind === "human" || (vote.curationActorKind === "agent" && instructionNamesAPerson(vote.curationDelegation))
}
