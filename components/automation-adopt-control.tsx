"use client";

import { Plug } from "lucide-react";
import { useState } from "react";
import { rungText } from "../lib/agent-rungs";
import type { RungsState } from "./agent-rung-control";

export type AdoptHandlers = {
  rungs: RungsState;
  /** Adopts the automation and, when a rung is chosen, sets it: one action. Resolves to what happened in words; throws a sentence when nothing was changed. */
  onAdopt: (automationId: string, responsibility: string, rung: string | null, reason: string) => Promise<string>;
};

/**
 * Adopting a procedure for an admin: pick the responsibility it fills and how far it may go, then one button. The responsibilities are the site's registered agents; the
 * rungs are the ones that agent's definition uses. An agent's request to adopt arrives in the Notification Center instead.
 */
export function AdoptControl({ automationId, suggested, handlers }: { automationId: string; suggested?: string | null; handlers: AdoptHandlers }) {
  const rungs = handlers.rungs;
  const agents = rungs?.state === "loaded" ? rungs.agents : [];
  const [responsibility, setResponsibility] = useState<string>(suggested && agents.some((agent) => agent.responsibility === suggested) ? suggested : "");
  const [rung, setRung] = useState<string>("");
  const [reason, setReason] = useState("");
  const [phase, setPhase] = useState<"idle" | "working" | "done">("idle");
  const [message, setMessage] = useState<string | null>(null);
  if (rungs === null) return <p className="news-desk-delegation-note" data-adopt={automationId} data-adopt-state="loading" role="status">Reading the site&apos;s agents…</p>;
  if (rungs.state !== "loaded") {
    return <p className="news-desk-delegation-note" data-adopt={automationId} data-adopt-state={rungs.state}>{rungs.state === "forbidden" ? "Adopting a procedure is for admins. An agent can ask with papyrus procedures adopt, and an admin approves it in the Notification Center." : rungs.message}</p>;
  }
  const chosen = agents.find((agent) => agent.responsibility === (responsibility || suggested || ""));
  const selected = chosen?.responsibility ?? "";

  async function adopt() {
    if (!selected) {
      setMessage("Choose the responsibility this procedure fills.");
      return;
    }
    if (rung && !reason.trim()) {
      setMessage("Say why: the reason is kept with the rung change.");
      return;
    }
    setPhase("working");
    try {
      setMessage(await handlers.onAdopt(automationId, selected, rung || null, reason));
      setReason("");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Nothing was changed.");
    }
    setPhase("done");
  }

  return (
    <div className="grid max-w-md gap-3" data-adopt={automationId} data-adopt-state="loaded" role="group" aria-label={`Adopt ${automationId}`}>
      <p className="inline-flex items-center gap-1.5" data-adopt-status>
        <Plug aria-hidden="true" size={16} />
        {`${automationId} is not adopted, so the agent policy does not govern it and the runner starts nothing for it.`}
      </p>
      <label className="grid gap-1">
        Responsibility it fills
        <select value={selected} onChange={(event) => { setResponsibility(event.target.value); setRung(""); }} data-adopt-responsibility>
          <option value="">Choose…</option>
          {agents.map((agent) => <option key={agent.id} value={agent.responsibility}>{agent.responsibility}</option>)}
        </select>
      </label>
      <label className="grid gap-1">
        How far it may go
        <select value={rung} onChange={(event) => setRung(event.target.value)} disabled={!chosen} data-adopt-rung>
          <option value="">Leave it as it is ({chosen ? rungText(chosen.rung) : "off"})</option>
          {(chosen?.choices ?? []).filter((choice) => choice !== chosen?.rung).map((choice) => <option key={choice} value={choice}>{rungText(choice)}</option>)}
        </select>
      </label>
      <label className="grid gap-1">
        Reason
        <input type="text" value={reason} onChange={(event) => setReason(event.target.value)} placeholder="Why it is adopted at this level" data-adopt-reason />
      </label>
      <button type="button" onClick={() => void adopt()} disabled={phase === "working"} data-adopt-save>
        {phase === "working" ? "Adopting…" : "Adopt"}
      </button>
      {message ? <p className="news-desk-delegation-note" role="status" data-adopt-message>{message}</p> : null}
    </div>
  );
}
