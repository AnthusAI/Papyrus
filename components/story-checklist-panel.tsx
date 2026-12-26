"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { Ban, ChevronDown, ChevronUp, Circle, CircleCheck, CircleHelp, ListChecks, MessageSquarePlus, RotateCcw, SkipForward, X, type LucideIcon } from "lucide-react";
import { CopyEditFlags } from "./copy-edit-flags";
import { addStoryChecklistNote, loadStoryChecklistSteps, saveStoryChecklistStep } from "./story-checklist-client";
import {
  MANUAL_STEP_KEYS,
  VISIBLE_STEP_NOTES,
  noteProblem,
  STORY_STEP_STATE_PRESENTATION,
  checklistProgressText,
  claimsProgressText,
  formatStepTime,
  projectStoryStepIssues,
  stepActorText,
  stepChangeProblem,
  summarizeStoryChecklist,
  type StoryClaim,
  type StoryStepNote,
  type StoryStepRecord,
  type StoryStepState,
} from "../lib/story-checklist";

type Choice = "done" | "skipped" | "not_applicable" | "note";
const CHOICES: { state: Exclude<Choice, "note">; label: string; icon: LucideIcon }[] = [
  { state: "done", label: "Mark done", icon: CircleCheck },
  { state: "skipped", label: "Skip", icon: SkipForward },
  { state: "not_applicable", label: "Not applicable", icon: Ban },
];
const FACT_CHECK_STEP_KEY = "fact_check";
const COPY_EDIT_STEP_KEY = "copy_edit";
const STATE_ICONS: Record<StoryStepState, LucideIcon> = { open: Circle, done: CircleCheck, skipped: SkipForward, not_applicable: Ban };
/** A ticked box is a step that counts toward the progress: done, or not applicable. A skipped step was not done, so its box stays empty and its details say why. */
const isTicked = (state: StoryStepState) => state === "done" || state === "not_applicable";

/**
 * The Story's editorial checklist, as a plain list: a check box and the step's name, crossed out once ticked, and nothing else until a step is opened (PPY-7ff959).
 * The box marks a step done or opens it again; a review step's box opens its details, because its done needs a short note of what it found. A step's details hold its
 * state as a word and an icon, who changed it and when, the reason or findings, the notes, and the buttons to skip it, mark it not applicable (each needs a reason),
 * reopen it or add a note. The steps are read by the Story when the panel opens, never for a card. The commands an agent runs live in the CLI and the agent's context,
 * not here.
 */
export function StoryChecklistPanel({ lineageId, storyIssueId, claims = [], onChanged }: { lineageId: string; storyIssueId: string; claims?: readonly StoryClaim[]; onChanged?: () => void }) {
  const [steps, setSteps] = useState<StoryStepRecord[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState<{ stepKey: string; choice: Choice } | null>(null);
  const [text, setText] = useState("");
  const [expandedNotes, setExpandedNotes] = useState<Set<string>>(new Set());
  const [openSteps, setOpenSteps] = useState<Set<string>>(new Set());
  const [savingKey, setSavingKey] = useState<string | null>(null);
  const [problem, setProblem] = useState<{ stepKey: string; message: string } | null>(null);
  const [flagsRefresh, setFlagsRefresh] = useState(0);   // bumped after every save, so the copy-edit step lists what is still open after a refused "done" too
  const load = useCallback(() => loadStoryChecklistSteps(lineageId).then(setSteps, reason => setError(reason instanceof Error ? reason.message : "Could not load the checklist.")), [lineageId]);
  useEffect(() => { setSteps(null); setError(null); setEditing(null); setOpenSteps(new Set()); void load(); }, [load]);
  const subTasks = useMemo(() => projectStoryStepIssues(storyIssueId, steps ?? []), [steps, storyIssueId]);
  const progress = useMemo(() => steps?.length ? checklistProgressText(summarizeStoryChecklist(steps, [], 0)) : null, [steps]);
  const choose = (stepKey: string, choice: Choice | null) => { setEditing(choice ? { stepKey, choice } : null); setText(""); setProblem(null); };
  const openStep = (stepKey: string) => setOpenSteps(current => new Set(current).add(stepKey));
  const toggleStep = (stepKey: string) => setOpenSteps(current => { const next = new Set(current); if (!next.delete(stepKey)) next.add(stepKey); return next; });
  const tick = (step: StoryStepRecord) => {
    if (isTicked(step.state)) void save(step, "open", {});
    else if (MANUAL_STEP_KEYS.includes(step.stepKey)) { openStep(step.stepKey); choose(step.stepKey, "done"); }
    else void save(step, "done", {});
  };
  const save = async (step: StoryStepRecord, state: StoryStepState, input: { reason?: string; note?: string }) => {
    const found = stepChangeProblem(step.stepKey, state, input);
    if (found) { setProblem({ stepKey: step.stepKey, message: found }); return; }
    setSavingKey(step.stepKey); setProblem(null);
    try {
      await saveStoryChecklistStep(lineageId, step.stepKey, state, input);
      choose(step.stepKey, null);
      await load();
      onChanged?.();
    } catch (reason) {
      openStep(step.stepKey);
      setProblem({ stepKey: step.stepKey, message: reason instanceof Error ? reason.message : "The change could not be saved." });
    } finally { setSavingKey(null); setFlagsRefresh(count => count + 1); }
  };
  const saveNote = async (step: StoryStepRecord) => {
    const found = noteProblem(text);
    if (found) { setProblem({ stepKey: step.stepKey, message: found }); return; }
    setSavingKey(step.stepKey); setProblem(null);
    try {
      await addStoryChecklistNote(lineageId, step.stepKey, text);
      choose(step.stepKey, null);
      setExpandedNotes(current => new Set(current).add(step.stepKey));
      await load();
      onChanged?.();
    } catch (reason) {
      setProblem({ stepKey: step.stepKey, message: reason instanceof Error ? reason.message : "The note could not be saved." });
    } finally { setSavingKey(null); }
  };
  return <section className="story-checklist" data-story-checklist aria-labelledby="story-checklist-heading">
    <h3 id="story-checklist-heading" className="story-checklist-heading"><ListChecks aria-hidden size={16} /> Checklist{progress ? <span className="story-checklist-progress">{progress}</span> : null}</h3>
    {error ? <p role="alert" className="story-checklist-note">{error}</p> : null}
    {!error && steps === null ? <p className="story-checklist-note" aria-busy="true">Loading the checklist.</p> : null}
    {steps && !steps.length ? <p className="story-checklist-note">This Story has no checklist yet. It gets one the next time it changes.</p> : null}
    {subTasks.length ? <ol className="story-checklist-steps">
        {subTasks.map(issue => {
          const step = issue.step;
          const busy = savingKey === step.stepKey;
          const open = editing?.stepKey === step.stepKey ? editing.choice : null;
          const shown = openSteps.has(step.stepKey);
          const detailsId = `story-step-details-${step.stepKey}`;
          const StateIcon = STATE_ICONS[step.state];
          const Chevron = shown ? ChevronUp : ChevronDown;
          return <li key={issue.id} className="story-checklist-step" data-step-key={step.stepKey} data-step-state={step.state}>
            <div className="story-checklist-row">
              <input type="checkbox" className="story-checklist-box" data-step-box aria-label={issue.title} checked={isTicked(step.state)} disabled={busy} onChange={() => tick(step)} />
              <button type="button" className="story-checklist-name" data-step-toggle aria-expanded={shown} aria-controls={detailsId} onClick={() => toggleStep(step.stepKey)}>
                <span className="story-checklist-title">{issue.title}</span><Chevron aria-hidden size={14} />
              </button>
            </div>
            {shown ? <div className="story-checklist-details" id={detailsId} data-step-details>
            <p className="story-checklist-state"><StateIcon aria-hidden size={14} />{STORY_STEP_STATE_PRESENTATION[step.state].label}</p>
            {issue.assignee || issue.updated_at ? <p className="story-checklist-meta">{[issue.assignee, formatStepTime(issue.updated_at)].filter(Boolean).join(" · ")}</p> : null}
            {issue.excerpt ? <p className="story-checklist-finding">{issue.excerpt}</p> : null}
            <div className="story-checklist-actions" data-story-step-actions={step.stepKey}>
              {open === null ? <div className="story-checklist-buttons">
                {step.state === "open"
                  ? CHOICES.map(({ state, label, icon: Icon }) => <button key={state} type="button" className="story-checklist-button" data-step-action={state} disabled={busy}
                      onClick={() => state === "done" && !MANUAL_STEP_KEYS.includes(step.stepKey) ? void save(step, "done", {}) : choose(step.stepKey, state)}><Icon aria-hidden size={14} />{label}</button>)
                  : <button type="button" className="story-checklist-button" data-step-action="open" disabled={busy} onClick={() => void save(step, "open", {})}><RotateCcw aria-hidden size={14} />Reopen</button>}
                <button type="button" className="story-checklist-button" data-step-action="note" disabled={busy} onClick={() => choose(step.stepKey, "note")}><MessageSquarePlus aria-hidden size={14} />Add note</button>
              </div> : <div className="story-checklist-form">
                <label htmlFor={`story-step-text-${step.stepKey}`}>{open === "note" ? "Your note, for whoever works on this Story next" : open === "done" ? "What the review found (required)" : open === "skipped" ? "Why it is skipped (required)" : "Why it does not apply (required)"}</label>
                <textarea id={`story-step-text-${step.stepKey}`} className="story-checklist-text" rows={3} value={text} onChange={event => setText(event.target.value)} />
                <div className="story-checklist-buttons">
                  <button type="button" className="story-checklist-button" data-step-action="save" disabled={busy} onClick={() => void (open === "note" ? saveNote(step) : save(step, open, open === "done" ? { note: text } : { reason: text }))}><CircleCheck aria-hidden size={14} />Save</button>
                  <button type="button" className="story-checklist-button" data-step-action="cancel" disabled={busy} onClick={() => choose(step.stepKey, null)}><X aria-hidden size={14} />Cancel</button>
                </div>
              </div>}
              {problem?.stepKey === step.stepKey ? <p role="alert" className="story-checklist-note" data-step-problem>{problem.message}</p> : null}
            </div>
            {step.stepKey === FACT_CHECK_STEP_KEY && claims.length ? <StoryClaimList claims={claims} /> : null}
            {step.stepKey === COPY_EDIT_STEP_KEY ? <CopyEditFlags lineageId={lineageId} refresh={flagsRefresh} onDismissed={() => { void load(); onChanged?.(); }} /> : null}
            {step.notes.length ? <StepNotes notes={step.notes} expanded={expandedNotes.has(step.stepKey)} onToggle={() => setExpandedNotes(current => { const next = new Set(current); if (!next.delete(step.stepKey)) next.add(step.stepKey); return next; })} /> : null}
            </div> : null}
          </li>;
        })}
      </ol> : null}
  </section>;
}

/** The notes left on a step, oldest first so the newest is last and nearest the buttons. More than a few are folded: the newest stay visible and the rest open on request. */
function StepNotes({ notes, expanded, onToggle }: { notes: StoryStepNote[]; expanded: boolean; onToggle: () => void }) {
  const folded = !expanded && notes.length > VISIBLE_STEP_NOTES;
  const shown = folded ? notes.slice(-VISIBLE_STEP_NOTES) : notes;
  const hidden = notes.length - shown.length;
  return <div className="story-checklist-notes" data-step-notes={notes.length}>
    {notes.length > VISIBLE_STEP_NOTES ? <button type="button" className="story-checklist-button story-checklist-fold" data-step-notes-toggle aria-expanded={!folded} onClick={onToggle}>
      {folded ? <ChevronDown aria-hidden size={14} /> : <ChevronUp aria-hidden size={14} />}{folded ? `Show ${hidden} earlier note${hidden === 1 ? "" : "s"}` : "Show only the newest notes"}</button> : null}
    <ol className="story-checklist-note-list">
      {shown.map((note, index) => <li key={`${note.at}-${index}`} className="story-checklist-note-item" data-step-note>
        <span className="story-checklist-note-text">{note.text}</span>
        <span className="story-checklist-meta">{[note.actorLabel ? `${note.actorLabel}${note.actorKind === "agent" ? " (agent)" : ""}` : "", formatStepTime(note.at)].filter(Boolean).join(" · ")}</span>
      </li>)}
    </ol>
  </div>;
}

/** Under the Fact-check step: each cited sentence of the draft with its status, a word and an icon (never colour alone), and for a checked one the line quoted from each source. */
function StoryClaimList({ claims }: { claims: readonly StoryClaim[] }) {
  return <div className="story-claims" data-story-claims={claims.length}>
    <p className="story-checklist-meta" data-story-claims-progress>{claimsProgressText(claims)}</p>
    <ol className="story-claim-list">
      {claims.map((claim, index) => {
        const checked = claim.status === "checked";
        const Icon = checked ? CircleCheck : CircleHelp;
        return <li key={`${claim.passage}-${index}`} className="story-claim" data-story-claim={claim.status}>
          <span className="story-claim-status"><Icon aria-hidden size={14} />{checked ? "Checked" : "Not checked"}</span>
          <span className="story-claim-text">{claim.text}</span>
          {claim.sources.map(source => <span key={source.key} className="story-claim-source" data-story-claim-source>
            {source.label}{source.sourceKind ? `, ${source.sourceKind}` : ""}{source.primary ? ", primary" : ""}{source.quote ? <q>{source.quote}</q> : null}
          </span>)}
        </li>;
      })}
    </ol>
  </div>;
}
