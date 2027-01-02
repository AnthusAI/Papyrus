"use client";

import { Check, CircleCheck, CircleX, Clock, Power, TriangleAlert } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { formatWhen } from "../lib/announcements-model";
import {
  DECISION_WORDS, EXAMPLE_OFF_DONE, REASON_NEEDED, SEVERITY_WORDS, STATE_WORDS, acceptedEntry, channelAndKind, evidenceWords, healthOf, healthWords, lastChange, rulesInState, whoAndWhen,
  type Health, type LearnedExample, type LearnedRule, type LearnedRulesApi, type LearnedRulesView,
} from "../lib/learned-rules";

type Notice = { kind: "ok" | "problem"; text: string } | null;
type Pending = { id: string; action: "accept" | "reject" | "retire" | "example" } | null;

const STATE_MARK = { proposed: Clock, accepted: CircleCheck, rejected: CircleX, retired: Power } as const;

/**
 * What the drafter learned from people's edits, and the switch for each thing it learned: the rules waiting for an admin, the rules the drafter reads now, the examples it reads, and
 * what was switched off or rejected. Every rule shows who and when, where it came from, and how its drafts ended (sent as written, changed by a person, not sent yet). A change asks
 * why and keeps it with who and when. The page reads on open and after each change and never subscribes to anything. Only an admin is answered; `canChange` says what this person sees.
 */
export function LearnedRulesPanel({ api, canChange }: { api: LearnedRulesApi; canChange: boolean }) {
  const [view, setView] = useState<LearnedRulesView | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [notice, setNotice] = useState<Notice>(null);
  const [pending, setPending] = useState<Pending>(null);
  const [reason, setReason] = useState("");
  const [formProblem, setFormProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const noticeRef = useRef<HTMLParagraphElement>(null);
  useEffect(() => { if (notice) noticeRef.current?.scrollIntoView({ block: "nearest" }); }, [notice]);
  const live = useRef(true);
  useEffect(() => {
    live.current = true;
    return () => { live.current = false; };
  }, []);

  const load = useCallback(async () => {
    try {
      const loaded = await api.load();
      if (!live.current) return;
      setProblem(null);
      setView(loaded);
    } catch (error) {
      if (live.current) setProblem(error instanceof Error ? error.message : "What the drafter learned could not be read.");
    }
  }, [api]);
  useEffect(() => { void load(); }, [load]);

  const begin = (id: string, action: NonNullable<Pending>["action"]) => {
    setPending({ id, action });
    setReason("");
    setFormProblem(null);
    setNotice(null);
  };

  const confirm = async () => {
    if (!pending) return;
    if (!reason.trim()) { setFormProblem(REASON_NEEDED); return; }
    setFormProblem(null);
    setBusy(true);
    setNotice(null);
    try {
      if (pending.action === "example") await api.switchExampleOff(pending.id, reason.trim());
      else await api.decide(pending.id, pending.action, reason.trim());
      setPending(null);
      setReason("");
      await load();
      setNotice({ kind: "ok", text: pending.action === "example" ? EXAMPLE_OFF_DONE : DECISION_WORDS[pending.action].done });
    } catch (error) {
      setNotice({ kind: "problem", text: error instanceof Error ? error.message : "Nothing was changed." });
    } finally {
      setBusy(false);
    }
  };

  const form = (id: string, action: NonNullable<Pending>["action"], label: string) => (
    pending?.id === id && pending.action === action ? (
      <div className="learned-rules__confirm" data-learned-confirm={id}>
        <label className="announcements__field">
          <span>Why (kept with who and when)</span>
          <input type="text" value={reason} maxLength={300} disabled={busy} autoFocus onChange={(event) => setReason(event.target.value)} data-learned-reason />
        </label>
        {formProblem ? <p className="learned-rules__problem" role="alert" data-learned-form-problem><TriangleAlert aria-hidden="true" size={16} /> {formProblem}</p> : null}
        <div className="announcements__actions">
          <button type="button" className="learned-rules__button learned-rules__button--primary" disabled={busy} onClick={() => void confirm()} data-learned-confirm-button>{label}</button>
          <button type="button" className="learned-rules__button" disabled={busy} onClick={() => setPending(null)}>Cancel</button>
        </div>
      </div>
    ) : null
  );

  const button = (id: string, action: NonNullable<Pending>["action"], label: string, icon: ReactNode) => (
    canChange && !(pending?.id === id && pending.action === action) ? (
      <button type="button" className="learned-rules__button" disabled={busy} onClick={() => begin(id, action)} data-learned-action={action} data-learned-target={id}>{icon} {label}</button>
    ) : null
  );

  if (problem && !view) return <p className="announcements__notice" data-kind="problem" role="alert" data-learned-problem><TriangleAlert aria-hidden="true" size={18} /> {problem}</p>;
  if (!view) return <p className="announcements__quiet" role="status" data-learned-loading>Reading what the drafter learned…</p>;

  const waiting = rulesInState(view.rules, "proposed");
  const inForce = rulesInState(view.rules, "accepted");
  const off = [...rulesInState(view.rules, "retired"), ...rulesInState(view.rules, "rejected")].sort((left, right) => (lastChange(right)?.at ?? "").localeCompare(lastChange(left)?.at ?? ""));
  const examples = view.overview?.examples ?? [];

  return (
    <div className="learned-rules" data-learned-rules>
      {notice ? <p ref={noticeRef} className="announcements__notice" data-kind={notice.kind} role="status" data-learned-notice>{notice.kind === "ok" ? <Check aria-hidden="true" size={18} /> : <TriangleAlert aria-hidden="true" size={18} />} {notice.text}</p> : null}
      {view.overviewProblem ? <p className="learned-rules__plain" data-learned-health-problem><TriangleAlert aria-hidden="true" size={16} /> How the drafts ended could not be counted: {view.overviewProblem}</p> : null}
      {!canChange ? <p className="learned-rules__plain" data-learned-readonly>Only an admin switches rules on or off.</p> : null}

      <section className="learned-rules__section" data-learned-section="waiting" aria-labelledby="learned-waiting">
        <h3 id="learned-waiting">Waiting for you</h3>
        {waiting.length === 0 ? <p className="learned-rules__plain" data-learned-empty="waiting">Nothing is waiting. The drafter proposes a rule when more than one edit teaches the same thing.</p> : (
          <ul className="learned-rules__list">
            {waiting.map((rule) => (
              <RuleRow key={rule.id} rule={rule} health={undefined}>
                <div className="announcements__actions">
                  {button(rule.id, "accept", DECISION_WORDS.accept.label, <CircleCheck aria-hidden="true" size={16} />)}
                  {button(rule.id, "reject", DECISION_WORDS.reject.label, <CircleX aria-hidden="true" size={16} />)}
                </div>
                {form(rule.id, "accept", "Accept this rule")}
                {form(rule.id, "reject", "Reject this rule")}
              </RuleRow>
            ))}
          </ul>
        )}
      </section>

      <section className="learned-rules__section" data-learned-section="in-force" aria-labelledby="learned-in-force">
        <h3 id="learned-in-force">The drafter reads these rules</h3>
        {inForce.length === 0 ? <p className="learned-rules__plain" data-learned-empty="in-force">No rule is in force. A rule starts to count once an admin accepts it.</p> : (
          <ul className="learned-rules__list">
            {inForce.map((rule) => (
              <RuleRow key={rule.id} rule={rule} health={healthOf(view, rule.id)} showHealth={view.overview !== null}>
                <div className="announcements__actions">{button(rule.id, "retire", DECISION_WORDS.retire.label, <Power aria-hidden="true" size={16} />)}</div>
                {form(rule.id, "retire", "Switch this rule off")}
              </RuleRow>
            ))}
          </ul>
        )}
      </section>

      <section className="learned-rules__section" data-learned-section="examples" aria-labelledby="learned-examples">
        <h3 id="learned-examples">The drafter reads these examples</h3>
        {view.overview === null ? <p className="learned-rules__plain" data-learned-empty="examples-unread">The examples could not be read, so none is listed.</p> : examples.length === 0 ? (
          <p className="learned-rules__plain" data-learned-empty="examples">No example is on. An edit becomes an example when a person gives it a scope wider than &quot;just this one&quot;.</p>
        ) : (
          <ul className="learned-rules__list">
            {examples.map((example) => (
              <ExampleRow key={example.delivery} example={example}>
                <div className="announcements__actions">{button(example.delivery, "example", "Switch off", <Power aria-hidden="true" size={16} />)}</div>
                {form(example.delivery, "example", "Switch this example off")}
              </ExampleRow>
            ))}
          </ul>
        )}
      </section>

      {off.length > 0 ? (
        <section className="learned-rules__section" data-learned-section="off" aria-labelledby="learned-off">
          <h3 id="learned-off">Switched off or rejected</h3>
          <ul className="learned-rules__list">
            {off.map((rule) => <RuleRow key={rule.id} rule={rule} health={undefined} />)}
          </ul>
        </section>
      ) : null}
    </div>
  );
}

function RuleRow({ rule, health, showHealth = false, children }: { rule: LearnedRule; health: Health | undefined; showHealth?: boolean; children?: ReactNode }) {
  const Mark = STATE_MARK[rule.state];
  const change = lastChange(rule);
  const accepted = acceptedEntry(rule);
  return (
    <li className="learned-rules__item" data-learned-rule={rule.id} data-learned-state={rule.state}>
      <p className="learned-rules__state"><Mark aria-hidden="true" size={16} /> <strong>{STATE_WORDS[rule.state]}</strong> · {channelAndKind(rule)} · {SEVERITY_WORDS[rule.severity]}</p>
      <p className="learned-rules__words" data-learned-guidance>{rule.guidance}</p>
      <p className="learned-rules__plain">{evidenceWords(rule)}.{rule.state === "proposed" && change ? ` Proposed ${whoAndWhen(change, formatWhen)}.` : ""}</p>
      {rule.state === "accepted" && accepted ? <p className="learned-rules__plain">Accepted {whoAndWhen(accepted, formatWhen)}: {accepted.note}</p> : null}
      {(rule.state === "retired" || rule.state === "rejected") && change ? <p className="learned-rules__plain">{rule.state === "retired" ? "Switched off" : "Rejected"} {whoAndWhen(change, formatWhen)}: {change.note}</p> : null}
      {showHealth ? <p className="learned-rules__plain" data-learned-health>{healthWords(health)}</p> : null}
      {children}
    </li>
  );
}

function ExampleRow({ example, children }: { example: LearnedExample; children?: ReactNode }) {
  return (
    <li className="learned-rules__item" data-learned-example={example.delivery}>
      <p className="learned-rules__state"><CircleCheck aria-hidden="true" size={16} /> <strong>In use</strong> · {example.scope ? `scope: ${example.scope.replace(/_/g, " ")}` : "scope not recorded"}</p>
      <p className="learned-rules__words" data-learned-example-reason>{example.reason ?? "No reason was given."}</p>
      <p className="learned-rules__plain">Recorded {whoAndWhen({ by: example.by, at: example.at }, formatWhen)}. The announcement it came from: {example.delivery}.</p>
      <p className="learned-rules__plain" data-learned-health>{healthWords(example.health)}</p>
      {children}
    </li>
  );
}
