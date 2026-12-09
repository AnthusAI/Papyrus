"use client";

import { useEffect, useState } from "react";
import type { AnnouncementsApi } from "../lib/announcements-client";
import { failureText } from "../lib/announcements-model";
import { opportunityXPostUrl } from "../lib/opportunity-x-reply";
import { opportunityReferenceShortlist, OPPORTUNITY_REFERENCE_DAYS, OPPORTUNITY_REFERENCE_MIN_STARS } from "../lib/opportunity-reference-shortlist";
import { starFeedKeys } from "../lib/reference-feed-pages";
import { loadReferenceFeedCorpusIds, readReferenceStarStream, searchReferences } from "./news-desk-taxonomy-client";
import { OpportunityXReply } from "./opportunity-x-reply";

export type OpportunityBrief = { referenceId: string; keywords: string[]; evidence: string; contribution: string };
export type OpportunityCandidate = {
  reference_id: string; conversation_id: string; target_post_id: string;
  post_text: string; reference_title: string; source_url: string; supporting_passage: string;
  contribution_to_review: string; source_already_linked: boolean;
  coverage: { root_seen: boolean; more_available: boolean };
};
type Decision = Pick<OpportunityCandidate, "reference_id" | "conversation_id" | "target_post_id"> & {
  draft: string; reason: string; action: "saved" | "dismissed"; decidedAt: string;
};
type Match = { id: string; title?: string | null; starRating?: number | null };

export function OpportunityBriefFields({ disabled, onChange }: {
  disabled: boolean; onChange: (value: OpportunityBrief | null) => void;
}) {
  const [query, setQuery] = useState("");
  const [matches, setMatches] = useState<Match[]>([]);
  const [referenceId, setReferenceId] = useState("");
  const [keywords, setKeywords] = useState("");
  const [evidence, setEvidence] = useState("");
  const [contribution, setContribution] = useState("");
  const [notice, setNotice] = useState("");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    onChange(referenceId ? { referenceId, keywords: keywords.split(",").map((s) => s.trim()).filter(Boolean), evidence, contribution } : null);
  }, [onChange, referenceId, keywords, evidence, contribution]);

  async function shortlist() {
    setLoading(true);
    setNotice("");
    setMatches([]);
    setReferenceId("");
    try {
      const corpora = await loadReferenceFeedCorpusIds();
      const pages = await Promise.all(starFeedKeys(corpora, OPPORTUNITY_REFERENCE_MIN_STARS).map((feedStateKey) =>
        readReferenceStarStream({ feedStateKey, limit: 20, sort: "newest", nextToken: null })));
      const recent = opportunityReferenceShortlist(pages.flatMap((page) => page.items));
      setMatches(recent);
      setNotice(recent.length ? "Highest rated first, newest within each rating. No X search ran." :
        "No recent accepted 4–5 star References found in the feed pages checked. Search by title to choose another source.");
    } catch {
      setNotice("Recent rated References could not be read. Nothing was searched on X.");
    } finally {
      setLoading(false);
    }
  }

  async function lookup() {
    setLoading(true);
    setNotice("");
    setMatches([]);
    setReferenceId("");
    try {
      const result = await searchReferences({ query: query.trim(), show: "accepted", minStars: OPPORTUNITY_REFERENCE_MIN_STARS, sort: "quality", limit: 12, cursor: null });
      const found = result.items.map(({ reference }) => reference);
      setMatches(found);
      setNotice(found.length ? "" : "No accepted 4–5 star References found.");
    } catch {
      setNotice("Reference search could not finish. Nothing was searched on X.");
    } finally {
      setLoading(false);
    }
  }

  return <fieldset disabled={disabled} className="announcements__field">
    <legend>Rank against an accepted Reference</legend>
    <p>Optional. Choose one Reference and give the point it supports. Without a brief, search only returns public posts.</p>
    <button type="button" disabled={loading} onClick={() => void shortlist()}>Show recent 4–5 star References</button>
    <p>Start with accepted sources filed in the last {OPPORTUNITY_REFERENCE_DAYS} days, or search by topic.</p>
    <label>Find a Reference <input value={query} onChange={(e) => setQuery(e.target.value)} maxLength={500} /></label>
    <button type="button" disabled={!query.trim() || loading} onClick={() => void lookup()}>Find accepted References</button>
    {notice ? <p role="status">{notice}</p> : null}
    {matches.length ? <label>Accepted Reference <select value={referenceId} onChange={(e) => setReferenceId(e.target.value)}>
      <option value="">Choose a Reference</option>
      {matches.map((ref) => <option key={ref.id} value={ref.id}>{ref.title || ref.id}{ref.starRating ? ` · ${ref.starRating} stars` : ""}</option>)}
    </select></label> : null}
    {referenceId ? <>
      <label>Phrases to match, separated by commas <input value={keywords} maxLength={648} onChange={(e) => setKeywords(e.target.value)} /></label>
      <label>Supporting passage <textarea value={evidence} maxLength={500} onChange={(e) => setEvidence(e.target.value)} /></label>
      <label>What we could add <textarea value={contribution} maxLength={1000} onChange={(e) => setContribution(e.target.value)} /></label>
    </> : null}
  </fieldset>;
}

export function RankedOpportunity({ candidate, runId, api, onDecision }: {
  candidate: OpportunityCandidate; runId: string; api: AnnouncementsApi; onDecision: () => void;
}) {
  const [draft, setDraft] = useState(candidate.contribution_to_review);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [committed, setCommitted] = useState(false);

  async function decide(action: Decision["action"]) {
    setBusy(true);
    setNotice("");
    try {
      const result = await api<{ outcome: string; decision: Decision }>("opportunitiesDecide", {
        run_id: runId, reference_id: candidate.reference_id, target_post_id: candidate.target_post_id,
        conversation_id: candidate.conversation_id, action, reason, draft: action === "saved" ? draft : "",
      });
      if (!result.ok) { setNotice(failureText(result)); return; }
      setCommitted(true);
      setNotice(result.outcome === "conflict" ? `Already ${result.decision.action} by an editor.` :
        action === "saved" ? "Saved to the newsroom. Nothing was posted." : "Dismissed for this publication.");
      onDecision();
    } catch {
      setNotice("Could not confirm the decision. Reopen the inbox or retry the same decision.");
    } finally {
      setBusy(false);
    }
  }

  return <section aria-label="Top opportunity">
    <h3>Top opportunity</h3>
    <p>{candidate.post_text}</p>
    <p><a href={candidate.source_url} target="_blank" rel="noreferrer">{candidate.reference_title}</a>: {candidate.supporting_passage}</p>
    <p>Only the search page was checked. {candidate.coverage.root_seen ? "The thread root was in that page." : "The thread root was not in that page."} Check the live post and replies on X before using this draft.</p>
    {candidate.source_already_linked ? <p>This source already appeared in the captured conversation. Check that your point is new.</p> : null}
    {!committed ? <>
      <OpportunityXReply targetPostId={candidate.target_post_id} draft={draft} onDraftChange={setDraft} />
      <label>Decision note (optional) <input value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} /></label>
      <button type="button" disabled={busy || !draft.trim() || draft.length > 1000} onClick={() => void decide("saved")}>Save opportunity</button>
      <button type="button" disabled={busy} onClick={() => void decide("dismissed")}>Dismiss conversation</button>
    </> : null}
    {notice ? <p role="status">{notice}</p> : null}
  </section>;
}

export function OpportunityInbox({ api, revision }: { api: AnnouncementsApi; revision: number }) {
  const [open, setOpen] = useState(false);
  const [decisions, setDecisions] = useState<Decision[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [notice, setNotice] = useState("");
  const [loading, setLoading] = useState(false);

  async function read(after?: string) {
    setLoading(true);
    setNotice("");
    try {
      const result = await api<{ decisions: Decision[]; nextCursor: string | null }>("opportunitiesInbox", after ? { cursor: after } : {});
      if (result.ok) {
        setDecisions((previous) => after ? [...previous, ...result.decisions] : result.decisions);
        setCursor(result.nextCursor);
      } else setNotice(failureText(result));
    } catch {
      setNotice("Saved decisions could not be read.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (open) void read();
    // Refresh after an editor records a decision; never a paid search.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, revision, api]);

  return <section aria-label="Saved opportunity decisions">
    <button type="button" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Hide opportunity decisions" : "Open opportunity decisions"}</button>
    {open ? <>
      {loading ? <p role="status">Reading saved decisions…</p> : null}
      {notice ? <p role="status">{notice}</p> : null}
      {!loading && !notice && !decisions.length ? <p>No saved decisions.</p> : null}
      {decisions.length ? <ul>{decisions.map((entry) => <li key={entry.conversation_id}>
        <strong>{entry.action === "saved" ? "Saved" : "Dismissed"}</strong>{" "}
        <a href={opportunityXPostUrl(entry.target_post_id) ?? undefined} target="_blank" rel="noreferrer">Open exact post on X</a>
        <p>Reference: {entry.reference_id}</p>
        {entry.draft ? <p>{entry.draft}</p> : null}
        {entry.reason ? <p>{entry.reason}</p> : null}
        <p>Stored decision only. The live post, replies and source have not been rechecked.</p>
      </li>)}</ul> : null}
      {cursor ? <button type="button" disabled={loading} onClick={() => void read(cursor)}>More decisions</button> : null}
    </> : null}
  </section>;
}
