/**
 * Adopting an automation from the newsroom: one action for the responsibility and the rung (docs/automations.md, "Adopting an automation"). The adoption goes to the
 * site's content-actions function (`adoptAutomation`), which admits only an admin who is a person; the rung then goes to the agent-policy function, the one writer of the
 * agent policy, exactly as the rung board does. An agent's request (`rr-adopt-...`) is carried out the same way when a person approves it in the Notification Center.
 */
import type { AdoptAutomationInput, AdoptAutomationResult } from "./content-actions-client";
import type { AgentRungsApi } from "./agent-rungs";
import { rungLabel } from "./agent-rungs";

export type AdoptionRequest = { automationId: string; responsibility: string; rung: string | null; reason: string; approvedRequestId?: string };
export type AdoptionDeps = { adopt: (input: AdoptAutomationInput) => Promise<AdoptAutomationResult>; rungs: AgentRungsApi };

/** Adopts, then sets the rung when one was asked for and it is not what the agent already has. Returns what happened, in a person's words. */
export async function adoptWithRung(request: AdoptionRequest, deps: AdoptionDeps): Promise<string> {
  const adopted = await deps.adopt({ automationId: request.automationId, responsibility: request.responsibility, ...(request.approvedRequestId ? { approvedRequestId: request.approvedRequestId } : {}) });
  const first = adopted.changed ? `${request.automationId} is adopted as ${request.responsibility}.` : `${request.automationId} was already adopted as ${request.responsibility}.`;
  if (!request.rung) return `${first} Its rung stays where it is until an admin sets one.`;
  try {
    const board = await deps.rungs.board();
    const agent = board.agents.find((entry) => entry.responsibility === request.responsibility);
    if (!agent) return `${first} ${request.responsibility} is not one of this site's registered agents, so there is no rung to set.`;
    if (agent.rung === request.rung) return `${first} It is already at ${rungLabel(request.rung)}.`;
    await deps.rungs.setRung(agent.id, request.rung, request.reason.trim() || `Adopted ${request.automationId} as ${request.responsibility}`);
    return `${first} Its rung is now ${rungLabel(request.rung)}.`;
  } catch (error) {
    const why = error instanceof Error && error.message ? ` ${error.message}` : "";
    return `${first} The rung was not set.${why} Set it on the Automation page.`;
  }
}
