/**
 * Adopting an automation from the newsroom: the Adopt control (responsibility and rung in one action), the adoption that goes to the content-actions function, and what
 * approving an agent's `rr-adopt-` request in the Notification Center carries out. Backend behaviour: features_backend/agents/automation-adoption-approval.feature.
 */
import assert from "node:assert/strict";
import * as React from "react";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { AdoptControl, type AdoptHandlers } from "../components/automation-adopt-control";
import { adoptWithRung } from "../lib/adoption";
import type { RungBoard, RungChange } from "../lib/agent-rungs";
import { adoptionGateAction } from "../lib/review-requests";

function text(html: string): string {
  return html.replace(/<[^>]+>/g, " ").replace(/&amp;/g, "&").replace(/&#x27;/g, "'").replace(/\s+/g, " ");
}

async function main() {
  (globalThis as { React?: typeof React }).React = React;

  // What approving the adoption gate's request does: adopt the automation onto the responsibility its id names, at the rung it asked for.
  const request = { id: "rr-adopt-shipped-release-catalog-intake", raisedBy: "adoption-gate", subject: { type: "automation", id: "shipped-release-catalog" },
    links: [{ type: "automation", id: "shipped-release-catalog", label: "shipped-release-catalog" }, { type: "adopt-rung", id: "draft", label: "rung draft" }] };
  assert.deepEqual(adoptionGateAction(request), { automationId: "shipped-release-catalog", responsibility: "intake", rung: "draft" });
  assert.deepEqual(adoptionGateAction({ ...request, id: "rr-adopt-shipped-release-catalog-intake-2", links: request.links.slice(0, 1) }), { automationId: "shipped-release-catalog", responsibility: "intake", rung: null });
  assert.equal(adoptionGateAction({ ...request, raisedBy: "publish-gate" }), null);
  assert.equal(adoptionGateAction({ ...request, subject: { type: "story", id: "x" } }), null);
  assert.equal(adoptionGateAction({ ...request, id: "rr-adopt-other-intake" }), null);

  const board: RungBoard = { policyVersion: 2, agents: [{ id: "shipped-release-catalog", responsibility: "intake", rung: "off", ceiling: "draft", choices: ["off", "observe", "propose", "draft"], overrides: 0 }] };
  const calls: string[] = [];
  const deps = {
    adopt: async (input: { automationId: string; responsibility: string; approvedRequestId?: string }) => {
      calls.push(`adopt ${input.automationId} ${input.responsibility}${input.approvedRequestId ? ` via ${input.approvedRequestId}` : ""}`);
      return { ok: true as const, automationId: input.automationId, responsibility: input.responsibility, changed: true, applied: true };
    },
    rungs: {
      board: async () => board,
      setRung: async (agent: string, rung: string, reason: string) => {
        calls.push(`rung ${agent} ${rung} (${reason})`);
        return { id: agent, responsibility: "intake", rung, ceiling: "draft", reason, changed: true, applied: true } as unknown as RungChange;
      },
    },
  };

  // One action: the adoption, then the rung, with the reason kept.
  const said = await adoptWithRung({ automationId: "shipped-release-catalog", responsibility: "intake", rung: "draft", reason: "Writes drafts only" }, deps);
  assert.deepEqual(calls, ["adopt shipped-release-catalog intake", "rung shipped-release-catalog draft (Writes drafts only)"]);
  assert.match(said, /shipped-release-catalog is adopted as intake\. Its rung is now Write drafts\./);

  // An approval carries the request's id, so the site adopts only what that request names; no rung asked for leaves the rung alone.
  calls.length = 0;
  assert.match(await adoptWithRung({ automationId: "shipped-release-catalog", responsibility: "intake", rung: null, reason: "", approvedRequestId: request.id }, deps), /rung stays where it is/);
  assert.deepEqual(calls, ["adopt shipped-release-catalog intake via rr-adopt-shipped-release-catalog-intake"]);

  // A rung that cannot be set does not hide that the adoption happened.
  const failing = { ...deps, rungs: { ...deps.rungs, setRung: async () => { throw new Error("Set it to propose or lower."); } } };
  assert.match(await adoptWithRung({ automationId: "shipped-release-catalog", responsibility: "intake", rung: "draft", reason: "x" }, failing), /is adopted as intake\. The rung was not set\. Set it to propose or lower\./);

  // The control: pick the responsibility and the rung, then one Adopt button.
  const handlers: AdoptHandlers = { rungs: { state: "loaded", agents: board.agents }, onAdopt: async () => "ok" };
  const html = renderToStaticMarkup(createElement(AdoptControl, { automationId: "shipped-release-catalog", suggested: "intake", handlers }));
  assert.match(text(html), /shipped-release-catalog is not adopted, so the agent policy does not govern it and the runner starts nothing for it\./);
  assert.match(html, /class="lucide lucide-plug/);
  assert.match(html, /data-adopt-save/);
  assert.deepEqual([...html.matchAll(/<option value="([^"]*)"/g)].map((match) => match[1]), ["", "intake", "", "observe", "propose", "draft"]);

  // Not loaded, or not an admin: words, and nothing to press.
  assert.match(renderToStaticMarkup(createElement(AdoptControl, { automationId: "a", handlers: { ...handlers, rungs: null } })), /data-adopt-state="loading"/);
  const forbidden = renderToStaticMarkup(createElement(AdoptControl, { automationId: "a", handlers: { ...handlers, rungs: { state: "forbidden", message: "x" } } }));
  assert.match(text(forbidden), /Adopting a procedure is for admins\. An agent can ask with papyrus procedures adopt, and an admin approves it in the Notification Center\./);
  assert.doesNotMatch(forbidden, /data-adopt-save/);
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
