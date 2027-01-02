"use client";

import { useCallback, useEffect, useState } from "react";
import { CircleSlash, OctagonAlert, TriangleAlert, X } from "lucide-react";
import { dismissCopyEditFlag, loadCopyEditFlags } from "./story-checklist-client";
import { dismissReasonProblem, formatStepTime, openFlagsSentence, type CopyEditFlag, type CopyEditFlagsResult } from "../lib/story-checklist";

/**
 * The flags the copy-edit step waits on (PPY-40e228, PPY-4551d5). The step closes only when every flag of the working version's check that asks for a decision is fixed in a
 * newer checked version or dismissed with a reason. The open flags come first, each with a Dismiss button that asks for the reason; the dismissed ones follow with their
 * reason, who dismissed them and when. A dismissal runs what `papyrus guidelines findings dismiss` runs, on the server, and belongs to the checked version it was made on.
 * `refresh` changes whenever the panel saved a step, so a refused "done" is followed by the list of what is still open.
 */
export function CopyEditFlags({ lineageId, refresh, onDismissed }: { lineageId: string; refresh: number; onDismissed: () => void }) {
  const [flags, setFlags] = useState<CopyEditFlagsResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [dismissing, setDismissing] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const load = useCallback(() => loadCopyEditFlags(lineageId).then(setFlags, failure => setError(failure instanceof Error ? failure.message : "Could not load the flags.")), [lineageId]);
  useEffect(() => { setError(null); void load(); }, [load, refresh]);
  const cancel = () => { setDismissing(null); setReason(""); setProblem(null); };
  const dismiss = async (flag: CopyEditFlag) => {
    const found = dismissReasonProblem(reason);
    if (found) { setProblem(found); return; }
    if (!flags) return;
    setSaving(true); setProblem(null);
    try {
      await dismissCopyEditFlag(flags.versionId, lineageId, flag.id, reason);
      cancel();
      await load();
      onDismissed();
    } catch (failure) {
      setProblem(failure instanceof Error ? failure.message : "The flag could not be dismissed.");
    } finally { setSaving(false); }
  };
  if (error) return <p role="alert" className="copy-edit-flags-note">{error}</p>;
  if (!flags) return <p className="copy-edit-flags-note" aria-busy="true">Loading the flags.</p>;
  if (!flags.checked) return <p className="copy-edit-flags-note" data-copy-edit-flags="unchecked">This version has no check yet.</p>;
  const sentence = openFlagsSentence(flags.open);
  if (!flags.open.length && !flags.dismissed.length) return null;
  return <div className="copy-edit-flags" data-copy-edit-flags={flags.open.length ? "open" : "clear"}>
    {sentence ? <p className="copy-edit-flags-note" data-copy-edit-flags-open-sentence>{sentence}</p> : null}
    {flags.open.length ? <ol className="copy-edit-flag-list" data-copy-edit-open={flags.open.length}>
      {flags.open.map(flag => <li key={flag.id} className="copy-edit-flag" data-copy-edit-flag={flag.id}>
        <FlagBody flag={flag} />
        {dismissing === flag.id ? <div className="copy-edit-flag-form">
          <label htmlFor={`copy-edit-reason-${flag.id}`}>Why the text is right as it stands (required)</label>
          <textarea id={`copy-edit-reason-${flag.id}`} className="copy-edit-flag-text" rows={3} value={reason} onChange={event => setReason(event.target.value)} />
          {problem ? <p role="alert" className="copy-edit-flags-note" data-copy-edit-problem>{problem}</p> : null}
          <div className="copy-edit-flag-buttons">
            <button type="button" className="copy-edit-flag-button" data-copy-edit-action="save" disabled={saving} onClick={() => void dismiss(flag)}><CircleSlash aria-hidden size={14} />Dismiss</button>
            <button type="button" className="copy-edit-flag-button" data-copy-edit-action="cancel" disabled={saving} onClick={cancel}><X aria-hidden size={14} />Cancel</button>
          </div>
        </div> : <div className="copy-edit-flag-buttons">
          <button type="button" className="copy-edit-flag-button" data-copy-edit-action="dismiss" onClick={() => { setDismissing(flag.id); setReason(""); setProblem(null); }}><CircleSlash aria-hidden size={14} />Dismiss</button>
        </div>}
      </li>)}
    </ol> : null}
    {flags.dismissed.length ? <section aria-labelledby="copy-edit-dismissed-heading" data-copy-edit-dismissed={flags.dismissed.length}>
      <h4 id="copy-edit-dismissed-heading" className="copy-edit-flags-heading">Dismissed</h4>
      <ol className="copy-edit-flag-list">
        {flags.dismissed.map(flag => <li key={flag.id} className="copy-edit-flag" data-copy-edit-flag={flag.id}>
          <FlagBody flag={flag} />
          <p className="copy-edit-flag-reason" data-copy-edit-reason><strong>Reason:</strong> {flag.reason}</p>
          <p className="copy-edit-flag-meta">{[flag.by ? `${flag.by}${flag.actorKind === "agent" ? " (agent)" : ""}` : "", formatStepTime(flag.at)].filter(Boolean).join(" · ")}</p>
        </li>)}
      </ol>
    </section> : null}
  </div>;
}

/** A flag's policy, with its severity as an icon and a word (never colour alone), the sentence it flagged and what the check said about it. */
function FlagBody({ flag }: { flag: CopyEditFlag }) {
  const Icon = flag.severity === "error" ? OctagonAlert : TriangleAlert;
  const word = flag.severity === "error" ? "Error" : "Warning";
  return <>
    <p className="copy-edit-flag-policy"><Icon aria-hidden size={14} /><span>{flag.policyId || flag.id}</span><span className="copy-edit-flag-severity">{word}</span></p>
    {flag.excerpt ? <p className="copy-edit-flag-excerpt"><q>{flag.excerpt}</q></p> : null}
    {flag.message ? <p className="copy-edit-flag-message">{flag.message}</p> : null}
  </>;
}
