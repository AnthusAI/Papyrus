"use client";

import { ArrowRight, Wallet } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { BUDGET_PERIODS, budgetChangeText, budgetText, parseAmount, periodWords, waitingText, type Budget, type BudgetChange, type BudgetPeriod, type BudgetState } from "../lib/agent-budget";

/** What the Automation page knows of the budget: read, not readable by this person (setting it is for admins), or not read yet. */
export type BudgetViewState = ({ state: "loaded" } & BudgetState) | { state: "forbidden"; message: string } | { state: "unavailable"; message: string } | null;

export type BudgetHandlers = {
  budget: BudgetViewState;
  onPreview: (amountUsd: number, period: BudgetPeriod, reason: string) => Promise<BudgetChange>;
  onSave: (amountUsd: number, period: BudgetPeriod, reason: string) => Promise<BudgetChange>;
};

type Phase = "idle" | "working" | "previewed" | "saving";
type Previewed = { amountUsd: number; period: BudgetPeriod; reason: string; change: BudgetChange };

/**
 * The site's AI budget: what paid agent work may spend in each cycle. It shows the budget now, and a form (amount, period, and the reason that is kept with the change)
 * whose Preview names the budget before and after and the agent work waiting for it, and whose Save keeps the change as a new version of the agent policy and sends the
 * waiting work to run again. The agent-policy function admits only an admin signed in here and answers in words, which this shows as they are.
 */
export function BudgetControl({ handlers, initialMessage = null, initialPreview = null }: { handlers: BudgetHandlers; initialMessage?: string | null; initialPreview?: Previewed | null }) {
  const read = handlers.budget;
  const shown = read?.state === "loaded" ? read : null;
  const [amount, setAmount] = useState(initialPreview ? String(initialPreview.amountUsd) : "");
  const [period, setPeriod] = useState<BudgetPeriod | "">(initialPreview?.period ?? "");
  const [reason, setReason] = useState(initialPreview?.reason ?? "");
  const [phase, setPhase] = useState<Phase>(initialPreview ? "previewed" : "idle");
  const [previewed, setPreviewed] = useState<Previewed | null>(initialPreview);
  const [message, setMessage] = useState<string | null>(initialMessage);
  if (read === null) return <p className="news-desk-delegation-note" data-agent-budget-state="loading" role="status">Reading the AI budget…</p>;
  if (read.state !== "loaded") return <p className="news-desk-delegation-note" data-agent-budget-state={read.state}>{read.message}</p>;
  const current: Budget = shown?.budget ?? shown?.default ?? { amountUsd: 0, period: "month" };
  const chosenPeriod: BudgetPeriod = period || current.period;

  function edited<T>(set: (value: T) => void) {
    return (value: T) => {
      set(value);
      setPreviewed(null);
      setPhase("idle");
    };
  }

  function checked(): { amountUsd: number; reason: string } | null {
    const amountUsd = parseAmount(amount);
    if (amountUsd === null) {
      setMessage("Enter the budget as a number of dollars, such as 25.");
      return null;
    }
    if (!reason.trim()) {
      setMessage("Say why: the reason is kept with the change.");
      return null;
    }
    return { amountUsd, reason: reason.trim() };
  }

  async function preview() {
    const ready = checked();
    if (!ready) return;
    setPhase("working");
    setMessage(null);
    try {
      const change = await handlers.onPreview(ready.amountUsd, chosenPeriod, ready.reason);
      if (!change.changed) {
        setPreviewed(null);
        setPhase("idle");
        setMessage(`The budget is already ${budgetText(change.budget.after)}. Choose another amount or period to change it.`);
        return;
      }
      setPreviewed({ ...ready, period: chosenPeriod, change });
      setPhase("previewed");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Nothing was changed.");
      setPhase("idle");
    }
  }

  async function save() {
    if (!previewed) return;
    setPhase("saving");
    try {
      setMessage(budgetChangeText(await handlers.onSave(previewed.amountUsd, previewed.period, previewed.reason)));
      setAmount("");
      setReason("");
      setPreviewed(null);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Nothing was changed.");
    }
    setPhase("idle");
  }

  return (
    <div data-agent-budget data-agent-budget-state="loaded" data-agent-budget-current={shown?.budget ? `${shown.budget.amountUsd}/${shown.budget.period}` : "default"} role="group" aria-label="Set the AI budget">
      <p data-agent-budget-status className="inline-flex items-center gap-1.5">
        <Wallet aria-hidden="true" size={16} />
        {shown?.budget
          ? `Paid agent work may spend ${budgetText(shown.budget)}.`
          : `No budget has been set, so paid agent work may spend the usual ${budgetText(current)}.`}
      </p>
      <p className="news-desk-delegation-note" data-agent-budget-explain>
        {`At the budget, paid agent work waits for the next ${periodWords(current.period)} and nothing is lost; free checks, reading, editing and serving carry on. A cycle starts at midnight UTC, and a week on Monday. `}
        {waitingText(shown?.waiting.length ?? 0)}
      </p>
      <label>
        Budget in dollars
        <Input type="text" inputMode="decimal" value={amount} onChange={(event) => edited(setAmount)(event.target.value)} placeholder="25" data-agent-budget-amount />
      </label>
      <label>
        For each
        <select value={chosenPeriod} onChange={(event) => edited(setPeriod)(event.target.value as BudgetPeriod)} data-agent-budget-period>
          {BUDGET_PERIODS.map((value) => <option key={value} value={value}>{value}</option>)}
        </select>
      </label>
      <label>
        Reason
        <Input type="text" value={reason} onChange={(event) => edited(setReason)(event.target.value)} placeholder="Why it changes" data-agent-budget-reason />
      </label>
      <Button type="button" variant="outline" onClick={() => void preview()} disabled={phase === "working" || phase === "saving"} data-agent-budget-preview>
        {phase === "working" ? "Checking…" : "Preview the change"}
      </Button>
      {previewed ? (
        <div data-agent-budget-preview-result role="status">
          <p className="inline-flex items-center gap-1.5" data-agent-budget-before-after>
            {budgetText(previewed.change.budget.before)}
            <ArrowRight aria-hidden="true" size={16} />
            {budgetText(previewed.change.budget.after)}
            {` (agent policy version ${previewed.change.policyVersion.before} to ${previewed.change.policyVersion.after})`}
          </p>
          <p className="news-desk-delegation-note" data-agent-budget-preview-waiting>{waitingText(previewed.change.waiting.length)}</p>
          <Button type="button" onClick={() => void save()} disabled={phase === "saving"} data-agent-budget-save>
            {phase === "saving" ? "Saving…" : "Save the budget"}
          </Button>
        </div>
      ) : null}
      {message ? <p className="news-desk-delegation-note" role="status" data-agent-budget-message>{message}</p> : null}
    </div>
  );
}
