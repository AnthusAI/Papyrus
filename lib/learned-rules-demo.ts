import type { Health, LearnedExample, LearnedRule, LearnedRulesApi, LearnedRulesView, RuleState } from "./learned-rules";

/**
 * Seeded learned rules for `?demo=1` and the local preview: clearly fake edits and people, nothing real, and changes made in memory only. The shapes are the ones the backend answers
 * (`announcements/learned_rule_handlers.py`, `learned_overview.py`).
 */
const DAY = 86_400_000;
const at = (days: number, now: number) => new Date(now - days * DAY).toISOString().replace(/\.\d{3}Z$/, "Z");

function rule(id: string, fields: Partial<LearnedRule> & Pick<LearnedRule, "guidance" | "state" | "history">): LearnedRule {
  return { id, channel: "x", kind: "story_published", severity: "guidance", reason: "", evidence: [], against: [], ...fields };
}

const HEALTH: Record<string, Health> = {
  "rule-demo-verb": { drafts: 14, sentUnedited: 11, changedByAPerson: 2, notSent: 1 },
  "rule-demo-numbers": { drafts: 9, sentUnedited: 4, changedByAPerson: 5, notSent: 0 },
  "example-demo-1": { drafts: 6, sentUnedited: 5, changedByAPerson: 1, notSent: 0 },
  "example-demo-2": { drafts: 0, sentUnedited: 0, changedByAPerson: 0, notSent: 0 },
};

export function demoLearnedRules(now: number = Date.now()): { rules: LearnedRule[]; examples: LearnedExample[] } {
  return {
    rules: [
      rule("rule-demo-hook", { state: "proposed", guidance: "Name the Story's main finding in the first six words.", reason: "Three people moved the finding to the start.", evidence: ["demo-delivery-4", "demo-delivery-5", "demo-delivery-6"],
        history: [{ state: "proposed", by: "learner", at: at(1, now), note: "Three edits agree: the finding moves to the start" }] }),
      rule("rule-demo-verb", { state: "accepted", guidance: "Open with the verb that says what changed, not with the company's name.", reason: "Two people made the same change.", evidence: ["demo-delivery-1", "demo-delivery-2"],
        history: [{ state: "proposed", by: "learner", at: at(20, now), note: "Two edits agree" }, { state: "accepted", by: "demo admin", at: at(18, now), note: "Matches how we write", guidelineVersion: 4 }] }),
      rule("rule-demo-numbers", { state: "accepted", severity: "warn", guidance: "Write numbers as numerals and say what they count.", reason: "Edits replaced spelled-out numbers.", evidence: ["demo-delivery-2", "demo-delivery-3"], against: ["demo-delivery-7"],
        history: [{ state: "proposed", by: "learner", at: at(12, now), note: "Two edits agree" }, { state: "accepted", by: "demo admin", at: at(10, now), note: "Readers skim for numbers", guidelineVersion: 5 }] }),
      rule("rule-demo-hashtags", { state: "retired", guidance: "End every post with two hashtags.", reason: "Edits added hashtags.", evidence: ["demo-delivery-8"],
        history: [{ state: "proposed", by: "learner", at: at(40, now), note: "One edit" }, { state: "accepted", by: "demo admin", at: at(38, now), note: "Try it", guidelineVersion: 2 },
          { state: "retired", by: "demo admin", at: at(30, now), note: "Posts looked like ads", guidelineVersion: 3 }] }),
      rule("rule-demo-emoji", { state: "rejected", guidance: "Add a pointing-hand emoji before the link.", reason: "One edit added an emoji.", evidence: ["demo-delivery-9"],
        history: [{ state: "proposed", by: "learner", at: at(25, now), note: "One edit" }, { state: "rejected", by: "demo admin", at: at(24, now), note: "Too decorative" }] }),
    ],
    examples: [
      { delivery: "announcement-demo-harbor#x#handle-demo#g1", scope: "channel", by: "demo editor", at: at(9, now), reason: "Shorter, and the link comes first", health: HEALTH["example-demo-1"] },
      { delivery: "announcement-demo-tides#x#handle-demo#g1", scope: "kind", by: "demo editor", at: at(2, now), reason: null, health: HEALTH["example-demo-2"] },
    ],
  };
}

/** The demo's api: the same answers and refusals as the real one, kept in memory, so a person can switch a rule off and see the page change. Nothing is sent anywhere. */
export function createDemoLearnedRulesApi(now: () => number = Date.now): LearnedRulesApi {
  const seeded = demoLearnedRules(now());
  let rules = seeded.rules;
  let examples = seeded.examples;
  const next: Record<"accept" | "reject" | "retire", RuleState> = { accept: "accepted", reject: "rejected", retire: "retired" };
  const needed: Record<"accept" | "reject" | "retire", RuleState> = { accept: "proposed", reject: "proposed", retire: "accepted" };
  return {
    async load(): Promise<LearnedRulesView> {
      return {
        rules,
        overview: { examples, rules: rules.filter((entry) => entry.state === "accepted" || entry.state === "retired").map((entry) => ({ id: entry.id, health: HEALTH[entry.id] ?? { drafts: 0, sentUnedited: 0, changedByAPerson: 0, notSent: 0 } })) },
        overviewProblem: null,
      };
    },
    async decide(id, decision, reason) {
      const found = rules.find((entry) => entry.id === id);
      if (!found) throw new Error(`There is no learned rule ${id}.`);
      if (found.state !== needed[decision]) throw new Error(`${id} is ${found.state}; only a ${needed[decision]} rule is ${next[decision]}.`);
      if (!reason.trim()) throw new Error("A change to a learned rule needs a reason.");
      rules = rules.map((entry) => (entry.id === id ? { ...entry, state: next[decision], history: [...entry.history, { state: next[decision], by: "demo", at: new Date(now()).toISOString(), note: reason.trim() }] } : entry));
    },
    async switchExampleOff(delivery, reason) {
      if (!reason.trim()) throw new Error("A change to a learned rule needs a reason.");
      if (!examples.some((entry) => entry.delivery === delivery)) throw new Error(`${delivery} is not an active example, so there is nothing to stop.`);
      examples = examples.filter((entry) => entry.delivery !== delivery);
    },
  };
}
