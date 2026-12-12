"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { generateClient } from "aws-amplify/data";
import { agentBudgetApi, createDemoBudgetApi, type AgentBudgetApi } from "../lib/agent-budget";
import { agentPokeInApi, createDemoPokeInApi, type AgentPokeInApi } from "../lib/agent-poke-in";
import { agentRungsApi, createDemoRungsApi, type AgentRungsApi } from "../lib/agent-rungs";
import { adoptWithRung } from "../lib/adoption";
import type { AdoptAutomationInput } from "../lib/content-actions-client";
import { loadAutomationOverview, runAutomationNow } from "../lib/automation-client";
import { FIXTURE_AUTOMATION_OVERVIEW } from "../lib/automation-fixture";
import type { AutomationResult } from "../lib/automation-overview";
import type { BudgetHandlers, BudgetViewState } from "./agent-budget-control";
import type { PausesState, PokeInHandlers } from "./agent-poke-in-control";
import type { RungHandlers, RungsState } from "./agent-rung-control";
import type { AdoptHandlers } from "./automation-adopt-control";
import { AutomationView } from "./automation-view";

const REFRESH_MILLISECONDS = 60_000;

/** Administration, Automation: loads the records and their recent runs, and refreshes each minute. Pause, resume and wake now go through the poke-in doors; each agent's rung through the rung board; the site's AI budget through the budget control. */
export function AutomationPanel({ isDemo }: { isDemo: boolean }) {
  const [result, setResult] = useState<AutomationResult | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [pauses, setPauses] = useState<PausesState>(null);
  const pokeInApi = useMemo<AgentPokeInApi>(() => {
    if (isDemo) return createDemoPokeInApi();
    const client = generateClient({ authMode: "userPool" });
    return agentPokeInApi((request) => client.graphql(request) as Promise<unknown>);
  }, [isDemo]);

  const [rungs, setRungs] = useState<RungsState>(null);
  const rungsApi = useMemo<AgentRungsApi>(() => {
    if (isDemo) return createDemoRungsApi();
    const client = generateClient({ authMode: "userPool" });
    return agentRungsApi((request) => client.graphql(request) as Promise<unknown>);
  }, [isDemo]);

  const [budget, setBudget] = useState<BudgetViewState>(null);
  const budgetApi = useMemo<AgentBudgetApi>(() => {
    if (isDemo) return createDemoBudgetApi();
    const client = generateClient({ authMode: "userPool" });
    return agentBudgetApi((request) => client.graphql(request) as Promise<unknown>);
  }, [isDemo]);

  const readBudget = useCallback(async () => {
    try {
      setBudget({ state: "loaded", ...(await budgetApi.read()) });
    } catch (error) {
      const message = error instanceof Error ? error.message : "The AI budget could not be read.";
      setBudget({ state: /admins|signed in/i.test(message) ? "forbidden" : "unavailable", message });
    }
  }, [budgetApi]);

  useEffect(() => {
    void readBudget();
  }, [readBudget]);

  const readRungs = useCallback(async () => {
    try {
      const read = await rungsApi.board();
      setRungs({ state: "loaded", agents: read.agents });
    } catch (error) {
      const message = error instanceof Error ? error.message : "The rungs could not be read.";
      setRungs({ state: /admins|signed in/i.test(message) ? "forbidden" : "unavailable", message });
    }
  }, [rungsApi]);

  useEffect(() => {
    void readRungs();
  }, [readRungs]);

  const readPauses = useCallback(async () => {
    try {
      const read = await pokeInApi.pauses();
      setPauses({ state: "loaded", site: read.site, agents: read.agents });
    } catch (error) {
      const message = error instanceof Error ? error.message : "The pauses could not be read.";
      setPauses({ state: /admins|signed in/i.test(message) ? "forbidden" : "unavailable", message });
    }
  }, [pokeInApi]);

  useEffect(() => {
    void readPauses();
  }, [readPauses]);

  useEffect(() => {
    // A line on Today opens the runs of one automation: `?automation=<id>`.
    const requested = new URLSearchParams(window.location.search).get("automation");
    if (requested) setSelectedId(requested);
  }, []);

  useEffect(() => {
    if (isDemo) {
      setResult(FIXTURE_AUTOMATION_OVERVIEW);
      return;
    }
    let live = true;
    const refresh = async () => {
      try {
        const next = await loadAutomationOverview();
        if (live) setResult(next);
      } catch {
        if (live) setResult({ state: "unavailable" });
      }
    };
    void refresh();
    const timer = window.setInterval(() => void refresh(), REFRESH_MILLISECONDS);
    return () => {
      live = false;
      window.clearInterval(timer);
    };
  }, [isDemo]);

  const runNow = isDemo ? undefined : async (automationId: string, input: Record<string, unknown> | null) => {
    const outcome = await runAutomationNow(automationId, input);
    try {
      setResult(await loadAutomationOverview());   // show the new run without waiting for the minute
    } catch {
      /* the next refresh will */
    }
    return outcome;
  };

  const pokeIn: PokeInHandlers = {
    pauses,
    onPause: async (agent, reason) => {
      const answer = await pokeInApi.pause(agent, reason);
      await readPauses();
      return answer;
    },
    onResume: async (agent, reason) => {
      const answer = await pokeInApi.resume(agent, reason);
      await readPauses();
      return answer;
    },
    onWake: (agent, subject, reason) => pokeInApi.wake(agent, subject, reason),
  };

  const rungHandlers: RungHandlers = {
    rungs,
    onSetRung: async (agent, rung, reason) => {
      const answer = await rungsApi.setRung(agent, rung, reason);
      setRungs({ state: "loaded", agents: answer.board.agents });
      return answer;
    },
  };

  const adoptHandlers: AdoptHandlers = {
    rungs,
    onAdopt: async (automationId, responsibility, rung, reason) => {
      // The demo workspace adopts in memory (nothing is sent); the live page goes to the site's content-actions function.
      const adopt = isDemo
        ? async (input: AdoptAutomationInput) => ({ ok: true as const, automationId: input.automationId, responsibility: input.responsibility, changed: true, applied: true })
        : (await import("../lib/content-actions-client")).adoptAutomation;
      const said = await adoptWithRung({ automationId, responsibility, rung, reason }, { adopt, rungs: rungsApi });
      if (isDemo) {
        setResult((current) => current && "automations" in current
          ? { ...current, automations: current.automations.map((item) => item.id === automationId ? { ...item, responsibility, adopted: true } : item) } : current);
      } else {
        try {
          setResult(await loadAutomationOverview());   // the automation is adopted now: show it so
        } catch {
          /* the next refresh will */
        }
      }
      await readRungs();
      return said;
    },
  };

  const budgetHandlers: BudgetHandlers = {
    budget,
    onPreview: (amountUsd, period, reason) => budgetApi.preview(amountUsd, period, reason),
    onSave: async (amountUsd, period, reason) => {
      try {
        return await budgetApi.save(amountUsd, period, reason);
      } finally {
        await readBudget();   // a refusal after the version was saved (the wakes could not be sent) still changed the budget shown
      }
    },
  };

  return <AutomationView result={result} selectedId={selectedId} onSelect={setSelectedId} demo={isDemo} onRunNow={runNow} pokeIn={pokeIn} rungs={rungHandlers} adopt={adoptHandlers} budget={budgetHandlers} />;
}
