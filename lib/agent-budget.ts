/**
 * The console's door to the site's AI budget (src/papyrus_content/agent_policy/console_budget.py): what paid agent work may spend in each cycle, read and set with a
 * person's ordinary admin sign-in. Both go to the site's agent-policy function (`agentPolicyChange`), which admits only an admin signed in to the console and runs the
 * same change as `papyrus procedures set-budget`: a new version of the agent policy with who, when and why, and, on a save, the wakes that waited for the budget put back
 * on the site's queue, oldest first. A preview (`apply` false) writes nothing and names the budget before and after and the waiting wakes.
 */
import { AGENT_POLICY_CHANGE } from "./announcement-review-client";

export type BudgetPeriod = "day" | "week" | "month";
export type Budget = { amountUsd: number; period: BudgetPeriod };
export type BudgetState = { policyVersion: number; budget: Budget | null; isDefault: boolean; default: Budget; waiting: string[] };
export type BudgetChange = {
  action: "dry-run" | "apply";
  budget: { before: Budget | null; after: Budget };
  changed: boolean;
  applied: boolean;
  policyVersion: { before: number; after: number };
  waiting: string[];
  release?: { released: string[]; unreleasable: string[]; releasedAt: string };
};

export const BUDGET_PERIODS: BudgetPeriod[] = ["day", "week", "month"];
const PERIOD_WORDS: Record<BudgetPeriod, { each: string; cycle: string }> = {
  day: { each: "a day", cycle: "day" },
  week: { each: "a week", cycle: "week" },
  month: { each: "a month", cycle: "month" },
};

export type AgentBudgetApi = {
  read(): Promise<BudgetState>;
  preview(amountUsd: number, period: BudgetPeriod, reason: string): Promise<BudgetChange>;
  save(amountUsd: number, period: BudgetPeriod, reason: string): Promise<BudgetChange>;
};

export type BudgetTransport = (request: { query: string; variables: { input: string } }) => Promise<unknown>;

type GraphQLResult = { data?: Record<string, unknown>; errors?: { message?: string; errorType?: string }[] };

/** "$25 a week", in dollars with cents only when there are some. */
export function budgetText(budget: Budget | null): string {
  if (!budget) return "no budget";
  const dollars = Number.isInteger(budget.amountUsd) ? String(budget.amountUsd) : budget.amountUsd.toFixed(2);
  return `$${dollars} ${PERIOD_WORDS[budget.period].each}`;
}

export function periodWords(period: BudgetPeriod): string {
  return PERIOD_WORDS[period].cycle;
}

/** The amount typed in the box: a number of dollars from 0 (cents allowed), or null when it is not one. */
export function parseAmount(text: string): number | null {
  const trimmed = text.trim().replace(/^\$/, "");
  if (!/^\d+(\.\d{1,2})?$/.test(trimmed)) return null;
  return Number(trimmed);
}

/** A refusal in words a person reads; the function's own sentence when it gave one. */
export function budgetRefusalText(code: string, message?: string): string {
  if (message) return message;
  if (code === "human_required") return "Only a person signed in to the newsroom sets the budget. Nothing was changed.";
  if (code === "not_authorized" || code === "forbidden") return "Setting the AI budget is for admins. Nothing was changed.";
  return "The AI budget could not be reached. Nothing was changed; try again in a minute.";
}

export function waitingText(count: number): string {
  if (count === 0) return "No agent work is waiting for the budget.";
  return `${count} ${count === 1 ? "wake is" : "wakes are"} waiting for the budget; saving sends ${count === 1 ? "it" : "them"} to run again, oldest first.`;
}

/** What the page says once a budget is saved. */
export function budgetChangeText(change: BudgetChange): string {
  if (!change.changed) return `The budget is already ${budgetText(change.budget.after)}. Nothing was saved.`;
  const saved = `Budget changed from ${budgetText(change.budget.before)} to ${budgetText(change.budget.after)} (agent policy version ${change.policyVersion.after}).`;
  const sent = change.release?.released.length ?? 0;
  const released = sent === 0 ? "No agent work was waiting." : `${sent} waiting ${sent === 1 ? "wake was" : "wakes were"} sent to run again, oldest first. Each checks the new budget when it arrives.`;
  return `${saved} ${released}`;
}

export function agentBudgetApi(transport: BudgetTransport): AgentBudgetApi {
  const send = async <T>(request: Record<string, unknown>): Promise<T> => {
    let result: GraphQLResult;
    try {
      result = (await transport({ query: AGENT_POLICY_CHANGE, variables: { input: JSON.stringify(request) } })) as GraphQLResult;
    } catch (error) {
      result = (error && typeof error === "object" && "errors" in error ? error : { errors: [{ message: "failed" }] }) as GraphQLResult;
    }
    if (result.errors?.some((entry) => /unauthorized|not authorized|forbidden/i.test(`${entry.errorType ?? ""} ${entry.message ?? ""}`))) throw new Error(budgetRefusalText("forbidden"));
    const raw = result.data?.agentPolicyChange;
    if (result.errors?.length || raw === undefined || raw === null) throw new Error(budgetRefusalText("unavailable"));
    const answer = (typeof raw === "string" ? JSON.parse(raw) : raw) as { ok?: boolean; result?: T; error?: string; message?: string };
    if (!answer || answer.ok !== true || answer.result === undefined) throw new Error(budgetRefusalText(String(answer?.error ?? "unavailable"), answer?.message));
    return answer.result;
  };
  const change = (amountUsd: number, period: BudgetPeriod, reason: string, apply: boolean) =>
    send<BudgetChange>({ op: "agents_set_budget", amount: amountUsd, period, reason: reason.trim(), apply });
  return {
    read: () => send<BudgetState>({ op: "agents_budget" }),
    preview: (amountUsd, period, reason) => change(amountUsd, period, reason, false),
    save: (amountUsd, period, reason) => change(amountUsd, period, reason, true),
  };
}

/** The demo workspace (`?demo=1`): the same answers, in memory. Nothing is sent anywhere. */
export function createDemoBudgetApi(): AgentBudgetApi {
  let policyVersion = 1;
  let budget: Budget | null = { amountUsd: 25, period: "week" };
  let waiting = ["rate|demo-story-1|demo", "announce|demo-story-2|demo"];
  const defaults: Budget = { amountUsd: 10, period: "month" };
  const run = (amountUsd: number, period: BudgetPeriod, reason: string, apply: boolean): BudgetChange => {
    if (!reason.trim()) throw new Error("A budget change needs a reason.");
    const before = budget;
    const after: Budget = { amountUsd, period };
    const changed = !before || before.amountUsd !== amountUsd || before.period !== period;
    const result: BudgetChange = { action: apply ? "apply" : "dry-run", budget: { before, after }, changed, applied: false, policyVersion: { before: policyVersion, after: changed ? policyVersion + 1 : policyVersion }, waiting: [...waiting] };
    if (apply && changed) {
      budget = after;
      policyVersion += 1;
      result.applied = true;
    }
    if (apply) {
      result.release = { released: [...waiting], unreleasable: [], releasedAt: new Date().toISOString() };
      waiting = [];
    }
    return result;
  };
  return {
    read: async () => ({ policyVersion, budget, isDefault: budget === null, default: defaults, waiting: [...waiting] }),
    preview: async (amountUsd, period, reason) => run(amountUsd, period, reason, false),
    save: async (amountUsd, period, reason) => run(amountUsd, period, reason, true),
  };
}
