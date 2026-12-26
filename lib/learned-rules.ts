/**
 * What the drafter learned from people's edits, as the learned rules page shows it (PPY-e705a8). The words are said here once, so the page, its demo and its specs read the same sentence.
 * The reads and the changes are the same operations the command line runs (`papyrus announcements learned show | list | accept | reject | retire`, `examples stop`); the announcements
 * doors take who is asking from the signed-in session and only an admin is answered.
 */
import type { AnnouncementsDoor } from "./announcement-lines";
import { readDoor } from "./announcement-lines";
import type { AnnouncementsLearnedListResult, AnnouncementsLearnedRulesShowResult, ImageEnvelope, ImageOperations } from "./images/operations.generated";
import type { LearnedRulesWriteOperation } from "./announcements-write-door-client";

export type RuleState = "proposed" | "accepted" | "rejected" | "retired";

export type RuleHistoryEntry = { state: RuleState; by: string; at: string; note: string; guidelineVersion?: number };

export type LearnedRule = {
  id: string;
  channel: string;
  kind: string;
  guidance: string;
  severity: "guidance" | "warn";
  reason: string;
  state: RuleState;
  evidence: string[];
  against: string[];
  history: RuleHistoryEntry[];
  targets?: string;
  change?: "narrow" | "retire";
};

export type Health = { drafts: number; sentUnedited: number; changedByAPerson: number; notSent: number };

export type LearnedExample = { delivery: string; scope: string | null; by: string | null; at: string | null; reason: string | null; health: Health };

export type RuleHealth = { id: string; health: Health };

export type LearnedOverview = { examples: LearnedExample[]; rules: RuleHealth[] };

export type LearnedRulesView = {
  rules: LearnedRule[];
  /** Null when the drafts could not be counted (for example no X account is connected yet); the rules are still listed. */
  overview: LearnedOverview | null;
  /** Why the drafts could not be counted, in words. */
  overviewProblem: string | null;
};

export type LearnedRulesApi = {
  load(): Promise<LearnedRulesView>;
  decide(rule: string, decision: "accept" | "reject" | "retire", reason: string): Promise<void>;
  switchExampleOff(delivery: string, reason: string): Promise<void>;
};

export const STATE_WORDS: Record<RuleState, string> = { proposed: "Waiting for you", accepted: "In force", rejected: "Rejected", retired: "Switched off" };

export const SEVERITY_WORDS: Record<LearnedRule["severity"], string> = { guidance: "Guidance for the writer", warn: "Warning shown to the writer" };

export const DECISION_WORDS = {
  accept: { label: "Accept", done: "Accepted: the drafter reads it from the next draft." },
  reject: { label: "Reject", done: "Rejected: it is remembered and not proposed again unless new edits show it." },
  retire: { label: "Switch off", done: "Switched off: the next draft does not read it. Drafts already written keep their text." },
} as const;

export const EXAMPLE_OFF_DONE = "Switched off: the next draft does not read this example.";

export const REASON_NEEDED = "Say why: the reason is kept with who and when.";

export function whoAndWhen(entry: { by?: string | null; at?: string | null } | undefined, format: (iso: string | null | undefined) => string): string {
  if (!entry) return "";
  return [entry.by ? `by ${entry.by}` : "", entry.at ? `on ${format(entry.at)}` : ""].filter(Boolean).join(" ");
}

export function healthWords(health: Health | undefined): string {
  if (!health || health.drafts === 0) return "No draft has been written under it yet.";
  const drafts = `${health.drafts} ${health.drafts === 1 ? "draft" : "drafts"} written under it`;
  const parts = [`${health.sentUnedited} sent as written`, `${health.changedByAPerson} changed by a person`, `${health.notSent} not sent yet`];
  return `${drafts}: ${parts.join(", ")}.`;
}

/** The two lists the page shows first: what waits for an admin, and what the drafter reads now. Both newest first. */
export function rulesInState(rules: readonly LearnedRule[], state: RuleState): LearnedRule[] {
  return rules.filter((rule) => rule.state === state).sort((left, right) => latest(right).localeCompare(latest(left)));
}

function latest(rule: LearnedRule): string {
  return rule.history[rule.history.length - 1]?.at ?? "";
}

export function lastChange(rule: LearnedRule): RuleHistoryEntry | undefined {
  return rule.history[rule.history.length - 1];
}

export function acceptedEntry(rule: LearnedRule): RuleHistoryEntry | undefined {
  return rule.history.find((entry) => entry.state === "accepted");
}

export function healthOf(view: LearnedRulesView, rule: string): Health | undefined {
  return view.overview?.rules.find((entry) => entry.id === rule)?.health;
}

export function evidenceWords(rule: LearnedRule): string {
  const count = rule.evidence.length;
  const shown = `${count} ${count === 1 ? "edit" : "edits"} show it`;
  return rule.against.length > 0 ? `${shown}; ${rule.against.length} ${rule.against.length === 1 ? "argues" : "argue"} against it` : shown;
}

export function channelAndKind(rule: LearnedRule): string {
  const channel = rule.channel === "*" ? "Every channel" : rule.channel === "x" ? "X" : rule.channel;
  const kind = rule.kind === "*" ? "every kind of announcement" : rule.kind.replace(/_/g, " ");
  return `${channel}, ${kind}`;
}

type Envelope<T> = ImageEnvelope<T>;

function refusal(envelope: Envelope<unknown>): string {
  return envelope.ok ? "" : envelope.error.message || "The announcements service did not answer.";
}

export type LearnedRulesWriter = <Name extends LearnedRulesWriteOperation>(op: Name, input: ImageOperations[Name]["input"]) => Promise<Envelope<ImageOperations[Name]["result"]>>;

/** The page's api over the two announcements doors. A refusal reaches the page as the sentence the function gave. */
export function learnedRulesApi(door: AnnouncementsDoor, write: LearnedRulesWriter): LearnedRulesApi {
  const send = async <Name extends LearnedRulesWriteOperation>(op: Name, input: ImageOperations[Name]["input"]) => {
    let envelope: Envelope<unknown>;
    try {
      envelope = await write(op, input);
    } catch (error) {
      throw new Error(error instanceof Error && error.message ? error.message : "The announcements service did not answer. Nothing was changed.");
    }
    if (!envelope.ok) throw new Error(refusal(envelope));
  };
  return {
    async load() {
      const shown = (await readDoor(door, "announcements_learned_rules_show", {})) as AnnouncementsLearnedRulesShowResult;
      let overview: LearnedOverview | null = null;
      let overviewProblem: string | null = null;
      try {
        const listed = (await readDoor(door, "announcements_learned_list", {})) as AnnouncementsLearnedListResult;
        overview = { examples: listed.examples as unknown as LearnedExample[], rules: (listed.rules as unknown as { id: string; health: Health }[]).map(({ id, health }) => ({ id, health })) };
      } catch (error) {
        overviewProblem = error instanceof Error ? error.message : "How the rules are doing could not be read.";
      }
      return { rules: shown.rules as unknown as LearnedRule[], overview, overviewProblem };
    },
    async decide(rule, decision, reason) {
      await send(`announcements_learned_rules_${decision}` as const, { rule, reason } as never);
    },
    async switchExampleOff(delivery, reason) {
      await send("announcements_example_stop", { delivery, reason });
    },
  };
}
