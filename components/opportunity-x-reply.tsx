"use client";

import { useRef, useState } from "react";
import { opportunityXPostUrl, opportunityXReplyIntent } from "../lib/opportunity-x-reply";

export function OpportunityXReply({ targetPostId, draft, onDraftChange }: {
  targetPostId: string;
  draft: string;
  onDraftChange: (draft: string) => void;
}) {
  const field = useRef<HTMLTextAreaElement>(null);
  const [copyResult, setCopyResult] = useState("");
  const target = opportunityXPostUrl(targetPostId);
  if (!target) return null;
  const ready = Boolean(draft.trim());
  async function copyReply() {
    setCopyResult("");
    try {
      await navigator.clipboard.writeText(draft);
      setCopyResult("Reply copied.");
    } catch {
      field.current?.focus();
      field.current?.select();
      setCopyResult("Clipboard unavailable. The reply text is selected so you can copy it.");
    }
  }
  function openReply() {
    const intent = opportunityXReplyIntent(targetPostId, draft);
    if (intent) window.open(intent, "_blank", "noopener,noreferrer");
  }
  return <section className="announcements__reply-draft" aria-label="Prepare a reply">
    <label className="announcements__field">
      <span>Reply draft</span>
      <textarea ref={field} rows={4} maxLength={1000} value={draft} onChange={(event) => {
        setCopyResult("");
        onDraftChange(event.target.value);
      }} />
    </label>
    <div className="announcements__reply-actions">
      <button type="button" className="announcements__button announcements__button--primary" onClick={openReply} disabled={!ready}>
        Open reply composer on X
      </button>
      <button type="button" className="announcements__button" onClick={() => void copyReply()} disabled={!ready}>Copy reply</button>
      <a href={target} target="_blank" rel="noopener noreferrer">Open original post</a>
    </div>
    <p className="announcements__quiet">Check the target and signed-in account on X before posting. If X doesn’t prefill the reply, copy it and paste it into the original post’s reply box. Papyrus does not post.</p>
    {copyResult ? <p role="status">{copyResult}</p> : null}
  </section>;
}
