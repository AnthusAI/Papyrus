/**
 * The Automation page's AI budget control: the console reads and sets the site's budget through the agent-policy function (`agents_budget`, `agents_set_budget`), with
 * a person's ordinary admin sign-in, previews the change before it is saved, and says in words what the save did. Backend behaviour:
 * features_backend/agents/console-ai-budget.feature.
 */
import assert from "node:assert/strict";
import * as React from "react";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { BudgetControl, type BudgetHandlers } from "../components/agent-budget-control";
import { agentBudgetApi, budgetChangeText, budgetText, createDemoBudgetApi, parseAmount, waitingText, type BudgetChange, type BudgetState } from "../lib/agent-budget";
import { AGENT_POLICY_CHANGE } from "../lib/announcement-review-client";

function text(html: string): string {
  return html.replace(/<[^>]+>/g, " ").replace(/&amp;/g, "&").replace(/&#x27;/g, "'").replace(/\s+/g, " ");
}

async function main() {
  (globalThis as { React?: typeof React }).React = React;

  const state: BudgetState = { policyVersion: 3, budget: { amountUsd: 5, period: "week" }, isDefault: false, default: { amountUsd: 10, period: "month" }, waiting: ["rate|a|1", "rate|b|2"] };
  const preview: BudgetChange = { action: "dry-run", budget: { before: { amountUsd: 5, period: "week" }, after: { amountUsd: 20, period: "week" } }, changed: true, applied: false,
    policyVersion: { before: 3, after: 4 }, waiting: ["rate|a|1", "rate|b|2"] };
  const saved: BudgetChange = { ...preview, action: "apply", applied: true, release: { released: ["rate|a|1", "rate|b|2"], unreleasable: [], releasedAt: "2026-11-30T09:00:00Z" } };

  // The console sends the function's operation names through the agent-policy door; a preview says apply false and a save says apply true.
  const sent: { query: string; input: Record<string, unknown> }[] = [];
  const api = agentBudgetApi(async ({ query, variables }) => {
    const input = JSON.parse(variables.input) as Record<string, unknown>;
    sent.push({ query, input });
    const result = input.op === "agents_budget" ? state : input.apply ? saved : preview;
    return { data: { agentPolicyChange: JSON.stringify({ ok: true, result }) } };
  });
  assert.deepEqual(await api.read(), state);
  assert.deepEqual(await api.preview(20, "week", " Launch week "), preview);
  assert.equal(budgetChangeText(await api.save(20, "week", "Launch week")), "Budget changed from $5 a week to $20 a week (agent policy version 4). 2 waiting wakes were sent to run again, oldest first. Each checks the new budget when it arrives.");
  assert.deepEqual(sent, [
    { query: AGENT_POLICY_CHANGE, input: { op: "agents_budget" } },
    { query: AGENT_POLICY_CHANGE, input: { op: "agents_set_budget", amount: 20, period: "week", reason: "Launch week", apply: false } },
    { query: AGENT_POLICY_CHANGE, input: { op: "agents_set_budget", amount: 20, period: "week", reason: "Launch week", apply: true } },
  ]);

  // A refusal reads in the function's own words.
  const refusing = agentBudgetApi(async () => ({ data: { agentPolicyChange: JSON.stringify({ ok: false, error: "human_required", message: "Only a person signed in to the console changes the agent policy." }) } }));
  await assert.rejects(refusing.save(20, "week", "x"), /Only a person signed in to the console/);
  const unauthorized = agentBudgetApi(async () => ({ errors: [{ errorType: "Unauthorized", message: "Not Authorized" }] }));
  await assert.rejects(unauthorized.read(), /for admins/);

  // The control: the budget now in words, the waiting work, and the form with a Lucide icon.
  const handlers: BudgetHandlers = { budget: { state: "loaded", ...state }, onPreview: async () => preview, onSave: async () => saved };
  const html = renderToStaticMarkup(createElement(BudgetControl, { handlers }));
  assert.match(text(html), /Paid agent work may spend \$5 a week\./);
  assert.match(text(html), /2 wakes are waiting for the budget; saving sends them to run again, oldest first\./);
  assert.match(html, /class="lucide lucide-wallet/);
  assert.match(html, /data-agent-budget-amount/);
  assert.match(html, /data-agent-budget-reason/);
  assert.deepEqual([...html.matchAll(/<option value="([^"]+)"/g)].map((match) => match[1]), ["day", "week", "month"]);
  assert.match(html, /data-agent-budget-preview/);
  assert.doesNotMatch(html, /data-agent-budget-save/, "nothing to save until a change has been previewed");

  // A site with no budget says what it gets; a previewed change shows before and after, the waiting work and the Save button.
  const none = renderToStaticMarkup(createElement(BudgetControl, { handlers: { ...handlers, budget: { state: "loaded", ...state, budget: null, isDefault: true, waiting: [] } } }));
  assert.match(text(none), /No budget has been set, so paid agent work may spend the usual \$10 a month\./);
  assert.match(text(none), /No agent work is waiting for the budget\./);
  const previewed = renderToStaticMarkup(createElement(BudgetControl, { handlers, initialPreview: { amountUsd: 20, period: "week", reason: "Launch week", change: preview } }));
  assert.match(text(previewed), /\$5 a week\s+\$20 a week \(agent policy version 3 to 4\)/);
  assert.match(text(previewed), /2 wakes are waiting/);
  assert.match(previewed, /data-agent-budget-save/);
  assert.match(previewed, /lucide-arrow-right/);

  // Not loaded or not an admin: words, and nothing to press.
  const loading = renderToStaticMarkup(createElement(BudgetControl, { handlers: { ...handlers, budget: null } }));
  assert.match(loading, /data-agent-budget-state="loading"/);
  const forbidden = renderToStaticMarkup(createElement(BudgetControl, { handlers: { ...handlers, budget: { state: "forbidden", message: "Setting the AI budget is for admins. Nothing was changed." } } }));
  assert.match(text(forbidden), /for admins/);
  assert.doesNotMatch(forbidden, /data-agent-budget-preview/);

  assert.equal(parseAmount(" $25 "), 25);
  assert.equal(parseAmount("12.5"), 12.5);
  assert.equal(parseAmount("0"), 0);
  assert.equal(parseAmount("-3"), null);
  assert.equal(parseAmount("ten"), null);
  assert.equal(parseAmount(""), null);
  assert.equal(budgetText({ amountUsd: 12.5, period: "day" }), "$12.50 a day");
  assert.equal(waitingText(1), "1 wake is waiting for the budget; saving sends it to run again, oldest first.");
  assert.equal(budgetChangeText({ ...saved, changed: false }), "The budget is already $20 a week. Nothing was saved.");

  // The demo workspace answers the same way: a preview writes nothing, a save changes the budget and sends the waiting work.
  const demo = createDemoBudgetApi();
  await assert.rejects(demo.save(30, "week", " "), /needs a reason/);
  const demoPreview = await demo.preview(30, "week", "Try it");
  assert.equal(demoPreview.applied, false);
  assert.equal((await demo.read()).budget?.amountUsd, 25);
  const demoSaved = await demo.save(30, "week", "Try it");
  assert.equal(demoSaved.applied, true);
  assert.equal(demoSaved.release?.released.length, 2);
  assert.deepEqual((await demo.read()).waiting, []);
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
