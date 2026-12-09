"use client";

import {
  Ban, Check, CircleCheck, CircleX, Clock, Copy, FlaskConical, KeyRound, ListChecks, Megaphone, Plug, Plus, Power, Save, Send, ShieldCheck, Star, Trash2, TriangleAlert, Unplug, UserCheck,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { callAnnouncements, type AnnouncementsApi } from "../lib/announcements-client";
import { announcementsDoor } from "../lib/announcements-door-client";
import { readDoor } from "../lib/announcement-lines";
import type { AnnouncementsAccountStatusResult } from "../lib/images/operations.generated";
import { createDemoAnnouncementsDoor } from "../lib/announcements-demo";
import { createFixtureApi } from "../lib/announcements-fixture";
import { createDemoReviewApi, type AnnouncementReviewApi } from "../lib/announcement-review-client";
import { callAnnouncementReview } from "../lib/announcement-review-door";
import {
  DEFAULT_REVIEW_REASON, REVIEW_OPTIONS, currentReviewText, inheritedTimingText, reviewLabel, timingChanged, timingExplanation, timingFields, timingProblem, withXStoryTiming,
  type ReviewApproval, type ReviewShown, type TimingFields,
} from "../lib/announcement-review-timing";
import {
  MODE_OPTIONS, QUALITY_FLOOR_STARS, SETUP_INTRO, STAR_CHOICES, STORY_TYPE_OPTIONS, X_PRICING_URL, X_STATE_STORAGE_KEY,
  ANY_RULE_WORDS, NO_BACKLOG_WORDS, RULES_NEEDED_WORDS, callbackUrl, connectionWords, hasMediaPermission, effectiveFromWords, failureText, formatDate, formatMoney, formatWhen, modeBlockers, newRule, ruleWords, setupSteps, toggled,
  type AnnouncementFailure, type AnnouncementMode, type AnnouncementRule, type AnnouncementSettings, type OpportunitySettings, type XStatus, type XUsage,
} from "../lib/announcements-model";
import { getPublicNewsroomBasePath, newsroomHref } from "../lib/newsroom-base-path";
import { getNewsroomNavHref } from "../lib/newsroom-nav";
import { AnnouncementsList } from "./announcement-lines";
import { AnnouncementsPauseCard } from "./announcements-pause";

import { OpportunitiesRunHistory } from "./opportunities-run-history";
import { OpportunityBriefFields, OpportunityInbox, RankedOpportunity, type OpportunityBrief, type OpportunityCandidate } from "./opportunities-inbox";
import { OpportunityXReply } from "./opportunity-x-reply";

type Message = { kind: "ok" | "problem"; text: string } | null;
type Section = { id: string; title: string };
type OpportunityCapture = {
  runId?: string;
  candidate?: OpportunityCandidate | null;
  candidateError?: string;
  capture: Record<string, { data: { id: string; conversation_id?: string; text: string }[]; meta: { more_available?: boolean } }>;
  receipt: { publicPosts: number; postsReturnedByX: number; usersReturnedByX: number; reservedUsd: string; estimatedUsd: string };
};
const emptyOpportunitySettings: OpportunitySettings = { enabled: false, budget: null, postPrice: null, userPrice: null };
const isFailure = (value: { ok: boolean }): value is AnnouncementFailure => value.ok === false;

const MODE_ICON = { off: Power, dry_run: FlaskConical, on: Send } as const;
const REVIEW_ICON = { hard: UserCheck, soft: Clock, none: Send } as const;
const PRICE_FIELDS: { key: "createPost" | "createPostWithUrl" | "deletePost" | "readPost"; label: string }[] = [
  { key: "createPostWithUrl", label: "Post with a link (every announcement)" },
  { key: "createPost", label: "Post without a link" },
  { key: "deletePost", label: "Delete a post" },
  { key: "readPost", label: "Read a post" },
];

/**
 * Administration, Announcements: the pause switch, the plain setup guide, the X app's keys (the secret is write only), the
 * connected account, the mode, the rules, how X story posts are reviewed and when they post, the budget and prices, and the list of announcements. Admins change; editors read.
 * It reads on open and after each action and never subscribes to anything.
 */
export function AnnouncementsPanel({ isAdmin, isDemo, sections }: { isAdmin: boolean; isDemo: boolean; sections: Section[] }) {
  const api: AnnouncementsApi = useMemo(() => (isDemo ? createFixtureApi() : callAnnouncements), [isDemo]);
  const door = useMemo(() => (isDemo ? createDemoAnnouncementsDoor() : announcementsDoor), [isDemo]);
  const review: AnnouncementReviewApi = useMemo(() => (isDemo ? createDemoReviewApi() : callAnnouncementReview), [isDemo]);
  const live = useRef(true);
  useEffect(() => {
    live.current = true;
    return () => { live.current = false; };
  }, []);

  const [saved, setSaved] = useState<AnnouncementSettings | null>(null);
  const [draft, setDraft] = useState<AnnouncementSettings | null>(null);
  const [status, setStatus] = useState<XStatus | null>(null);
  const [usage, setUsage] = useState<XUsage | null>(null);
  const [usageProblem, setUsageProblem] = useState<string | null>(null);
  const [spend, setSpend] = useState<AnnouncementsAccountStatusResult | null>(null);
  const [spendProblem, setSpendProblem] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [message, setMessage] = useState<Message>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [clientId, setClientId] = useState("");
  const [clientSecret, setClientSecret] = useState("");
  const [replacing, setReplacing] = useState(false);
  const [copied, setCopied] = useState(false);
  const [shownReview, setShownReview] = useState<ReviewShown | null>(null);
  const [reviewProblem, setReviewProblem] = useState<string | null>(null);
  const [chosenReview, setChosenReview] = useState<ReviewApproval | null>(null);
  const [reviewReason, setReviewReason] = useState("");
  const [timing, setTiming] = useState<TimingFields>({ windowMinutes: "", lockLeadMinutes: "" });
  const [opportunityQuery, setOpportunityQuery] = useState("");
  const [capture, setCapture] = useState<OpportunityCapture | null>(null);
  const [opportunityBrief, setOpportunityBrief] = useState<OpportunityBrief | null>(null);
  const [decisionRevision, setDecisionRevision] = useState(0);
  const incompleteBrief = opportunityBrief !== null && (!opportunityBrief.keywords.length || !opportunityBrief.evidence.trim() || !opportunityBrief.contribution.trim());
  const captureInFlight = useRef(false);
  const [replyTarget, setReplyTarget] = useState<string | null>(null);
  const [replyDrafts, setReplyDrafts] = useState<Record<string, string>>({});
  const [historyRevision, setHistoryRevision] = useState(0);

  const callback = useMemo(() => callbackUrl(typeof window === "undefined" ? "https://your-site.example" : window.location.origin, getPublicNewsroomBasePath()), []);

  const load = useCallback(async () => {
    const [settings, xStatus] = await Promise.all([api<{ settings: AnnouncementSettings }>("announcementsSettings"), api<{ status: XStatus }>("announcementsXStatus")]);
    if (!live.current) return;
    if (isFailure(settings)) return setProblem(failureText(settings));
    if (isFailure(xStatus)) return setProblem(failureText(xStatus));
    setProblem(null);
    setSaved(settings.settings);
    setDraft(settings.settings);
    setStatus(xStatus.status);
    setClientId((current) => current || xStatus.status.clientId || "");
    setTiming(timingFields(settings.settings.editWindows));
    if (xStatus.status.connection === "connected") {
      const used = await api<{ usage: XUsage }>("announcementsXUsage");
      if (!live.current) return;
      if (isFailure(used)) { setUsage(null); setUsageProblem(failureText(used)); } else { setUsage(used.usage); setUsageProblem(null); }
    } else { setUsage(null); setUsageProblem(null); }
    try {
      const counted = await readDoor(door, "announcements_account_status", {});
      if (!live.current) return;
      setSpend(counted); setSpendProblem(null);
    } catch (failure) {
      if (!live.current) return;
      setSpend(null); setSpendProblem(failure instanceof Error ? failure.message : "The spend could not be read.");
    }
  }, [api, door]);

  useEffect(() => { void load(); }, [load]);

  // The review is the announce rung of the agent policy, which only an admin signed in to the console reads and sets (the agent-policy function).
  const loadReview = useCallback(async () => {
    if (!isAdmin) return;
    try {
      const shown = await review.show();
      if (!live.current) return;
      setShownReview(shown); setReviewProblem(null); setChosenReview(shown.chosen?.approval ?? null);
    } catch (failure) {
      if (!live.current) return;
      setShownReview(null); setReviewProblem(failure instanceof Error ? failure.message : "The review could not be read.");
    }
  }, [isAdmin, review]);

  useEffect(() => { void loadReview(); }, [loadReview]);

  const act = async (label: string, work: () => Promise<Message>) => {
    setBusy(label);
    setMessage(null);
    try {
      const outcome = await work();
      if (live.current) setMessage(outcome);
    } finally {
      if (live.current) setBusy(null);
    }
  };

  const dirty = Boolean(saved && draft && JSON.stringify(saved) !== JSON.stringify(draft));
  const disabled = !isAdmin || busy !== null;

  const saveApp = () => act("app", async () => {
    const result = await api("announcementsXSaveApp", { clientId, clientSecret });
    if (isFailure(result)) return { kind: "problem", text: failureText(result) };
    setClientSecret("");
    setReplacing(false);
    await load();
    return { kind: "ok", text: "Secret saved. It is stored encrypted and will not be shown again." };
  });

  const connect = (referenceReads = false, mediaWrite = false) => act("connect", async () => {
    const begun = await api<{ authorizeUrl: string; state: string }>("announcementsXBegin", {
      redirectUri: callback,
      ...(referenceReads ? { referenceReads: true } : {}),
      ...(mediaWrite ? { mediaWrite: true } : {}),
    });
    if (isFailure(begun)) return { kind: "problem", text: failureText(begun) };
    if (isDemo) {
      await api("announcementsXComplete", { code: "demo", state: begun.state, redirectUri: callback });
      await load();
      return { kind: "ok", text: "Connected in the demo. No real account was contacted." };
    }
    window.sessionStorage.setItem(X_STATE_STORAGE_KEY, begun.state);
    window.location.assign(begun.authorizeUrl);
    return { kind: "ok", text: "Opening X…" };
  });

  const disconnect = () => act("disconnect", async () => {
    const result = await api("announcementsXDisconnect");
    if (isFailure(result)) return { kind: "problem", text: failureText(result) };
    await load();
    return { kind: "ok", text: "Disconnected. The permission was removed at X and the stored token was deleted. Announcements are paused." };
  });

  const saveSettings = () => act("save", async () => {
    if (!draft) return null;
    const result = await api("announcementsSaveSettings", { settings: draft });
    if (isFailure(result)) return { kind: "problem", text: failureText(result) };
    await load();
    return { kind: "ok", text: "Saved." };
  });

  const saveReviewAndTiming = () => act("review", async () => {
    if (!saved) return null;
    const reviewChanged = chosenReview !== null && chosenReview !== (shownReview?.chosen?.approval ?? null);
    const timingWasChanged = timingChanged(saved.editWindows, timing);
    const problemWithTiming = timingProblem(timing);
    if (problemWithTiming) return { kind: "problem", text: problemWithTiming };
    const said: string[] = [];
    if (reviewChanged && chosenReview) {
      try {
        await review.set(chosenReview, reviewReason);
      } catch (failure) {
        return { kind: "problem", text: `The review was not saved. ${failure instanceof Error ? failure.message : ""}`.trim() };
      }
      said.push(`X story posts: ${reviewLabel(chosenReview)}.`);
      setReviewReason("");
      await loadReview();
    }
    if (timingWasChanged) {
      const editWindows = withXStoryTiming(saved.editWindows, timing);
      const result = await api<{ settings: AnnouncementSettings }>("announcementsSaveSettings", { settings: { ...saved, editWindows } });
      if (isFailure(result)) return { kind: "problem", text: `${said.length ? `${said.join(" ")} ` : ""}The timing was not saved. ${failureText(result)}` };
      setSaved(result.settings);
      setDraft((current) => (current ? { ...current, editWindows: result.settings.editWindows } : current));
      setTiming(timingFields(result.settings.editWindows));
      said.push(timing.windowMinutes.trim() === "" ? "No time is set for X story posts." : `X story posts go ${timing.windowMinutes.trim()} minutes after the draft, locked ${timing.lockLeadMinutes.trim() || "0"} minutes before.`);
    }
    return { kind: "ok", text: `Saved. ${said.join(" ")}`.trim() };
  });
  const runOpportunitySearch = async () => {
    if (captureInFlight.current) return;
    captureInFlight.current = true;
    try {
      await act("opportunities", async () => {
        const result = await api<OpportunityCapture>("opportunitiesXSearch", { query: opportunityQuery.trim(), maxResults: 10, ...(opportunityBrief ? { brief: opportunityBrief } : {}) });
        if (live.current) setHistoryRevision((value) => value + 1);
        if (isFailure(result)) {
          const run = result.runId ? ` Search run: ${result.runId}.` : "";
          return { kind: "problem", text: failureText(result) + run };
        }
        if (live.current) setCapture(result);
        return { kind: "ok", text: result.receipt.publicPosts ? "Search complete. Nothing was posted." : "Search complete. No public posts matched." };
      });
    } finally {
      captureInFlight.current = false;
    }
  };

  const downloadOpportunityCapture = () => {
    if (!capture) return;
    const url = URL.createObjectURL(new Blob([JSON.stringify(capture.capture, null, 2)], { type: "application/json" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = "x-opportunities-capture.json";
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  const copyCallback = async () => {
    await navigator.clipboard.writeText(callback);
    setCopied(true);
    window.setTimeout(() => { if (live.current) setCopied(false); }, 2000);
  };

  if (problem) {
    return (
      <div className="announcements" data-news-desk-admin-panel="announcements">
        <Heading />
        <p className="announcements__notice" role="alert" data-announcements-problem><TriangleAlert aria-hidden="true" size={18} /> {problem}</p>
      </div>
    );
  }
  if (!saved || !draft || !status) {
    return <div className="announcements" data-news-desk-admin-panel="announcements"><Heading /><p className="announcements__quiet">Loading…</p></div>;
  }

  const patch = (changes: Partial<AnnouncementSettings>) => setDraft({ ...draft, ...changes });
  const patchRule = (index: number, changes: Partial<AnnouncementRule>) => patch({ rules: draft.rules.map((rule, at) => (at === index ? { ...rule, ...changes } : rule)) });
  const removeRule = (index: number) => patch({ rules: draft.rules.filter((_, at) => at !== index) });
  const addRule = () => patch({ rules: [...draft.rules, newRule()] });
  const sectionTitle = (id: string) => sections.find((section) => section.id === id)?.title ?? id;
  const connected = status.connection === "connected";
  const savedOpportunities = saved.opportunities ?? emptyOpportunitySettings;
  const draftOpportunities = draft.opportunities ?? emptyOpportunitySettings;
  const patchOpportunities = (changes: Partial<OpportunitySettings>) => patch({ opportunities: { ...draftOpportunities, ...changes } });
  const worstSearchCost = (Number(savedOpportunities.postPrice) + Number(savedOpportunities.userPrice)) * 10;

  return (
    <div className="announcements" data-news-desk-admin-panel="announcements">
      <Heading />

      <AnnouncementsPauseCard api={api} pause={saved.pause} canChange={isAdmin} onChanged={load} />

      {!isAdmin ? <p className="announcements__quiet" data-announcements-readonly>Only an admin can change these settings.</p> : null}
      {message ? <p className="announcements__notice" data-kind={message.kind} role="status" data-announcements-message>{message.kind === "ok" ? <Check aria-hidden="true" size={18} /> : <TriangleAlert aria-hidden="true" size={18} />} {message.text}</p> : null}

      <Card title="Set up your X account" note="A short guide. The full guide is docs/x-announcements-setup.md." id="setup">
        <p>{SETUP_INTRO}</p>
        <ol className="announcements__steps" data-announcements-steps>
          {setupSteps(callback).map((step) => (
            <li key={step.text}>
              {step.text}
              {step.copy ? (
                <span className="announcements__copy">
                  <code data-announcements-callback>{step.copy}</code>
                  <button type="button" className="announcements__button" onClick={() => void copyCallback()} data-announcements-copy>
                    {copied ? <><Check aria-hidden="true" size={16} /> Copied</> : <><Copy aria-hidden="true" size={16} /> Copy</>}
                  </button>
                </span>
              ) : null}
            </li>
          ))}
        </ol>
      </Card>

      <Card title="X app" note="Your own developer app. You pay X for it." id="app">
        <div className="announcements__fields">
          <label className="announcements__field">
            <span>Client ID</span>
            <input value={clientId} onChange={(event) => setClientId(event.target.value)} disabled={disabled} autoComplete="off" spellCheck={false} data-announcements-client-id />
          </label>
          {status.secretSaved && !replacing ? (
            <div className="announcements__field" data-announcements-secret-saved>
              <span>Client secret</span>
              <p className="announcements__saved"><CircleCheck aria-hidden="true" size={18} /> Secret saved{status.secretSavedAt ? `, ${formatWhen(status.secretSavedAt)}` : ""}. It is not shown again.</p>
              <button type="button" className="announcements__button" disabled={disabled} onClick={() => setReplacing(true)} data-announcements-replace-secret><KeyRound aria-hidden="true" size={16} /> Replace secret</button>
            </div>
          ) : (
            <label className="announcements__field">
              <span>Client secret</span>
              <input type="password" value={clientSecret} onChange={(event) => setClientSecret(event.target.value)} disabled={disabled} autoComplete="new-password" spellCheck={false} placeholder="Paste it here once" data-announcements-secret-input />
            </label>
          )}
        </div>
        {!status.secretSaved || replacing ? (
          <div className="announcements__actions">
            <button type="button" className="announcements__button announcements__button--primary" disabled={disabled || !clientId.trim() || !clientSecret.trim()} onClick={() => void saveApp()} data-announcements-save-app>
              <Save aria-hidden="true" size={16} /> Save keys
            </button>
            {replacing ? <button type="button" className="announcements__button" onClick={() => { setReplacing(false); setClientSecret(""); }}>Cancel</button> : null}
          </div>
        ) : null}
      </Card>

      <Card title="Connected account" note="The account the site posts from." id="account">
        <p className="announcements__status" data-announcements-connection data-connection={status.connection}>
          {connected ? <CircleCheck aria-hidden="true" size={20} /> : status.connection === "needs_reconnecting" ? <TriangleAlert aria-hidden="true" size={20} /> : <Unplug aria-hidden="true" size={20} />}
          <strong>{connectionWords(status)}</strong>
        </p>
        {status.connection !== "not_connected" ? (
          <dl className="announcements__facts" data-announcements-facts>
            <div><dt>Permissions</dt><dd>{status.scopes.length ? status.scopes.join(", ") : "none"}</dd></div>
            <div><dt>Last token refresh</dt><dd>{formatWhen(status.lastRefreshAt)}</dd></div>
            <div><dt>Refresh health</dt><dd>{status.refreshHealth.healthy ? "Healthy" : `Not healthy${status.refreshHealth.error ? `: ${status.refreshHealth.error}` : ""}`}</dd></div>
            <div><dt>Posts counted by X this cycle</dt><dd data-announcements-usage>{usage ? `${usage.postsThisCycle ?? "unknown"} of ${usage.postCap ?? "unknown"}` : usageProblem ?? "unknown"}</dd></div>
          </dl>
        ) : null}
        <div className="announcements__actions">
          {connected ? (<>
            {(!status.scopes.includes("bookmark.read") || !status.scopes.includes("like.read")) && !isDemo ? (
              <button type="button" className="announcements__button" disabled={disabled} onClick={() => void connect(true)}>
                Allow bookmark and like reads
              </button>
            ) : null}
            {!hasMediaPermission(status.scopes) && isAdmin && !isDemo ? (
              <button type="button" className="announcements__button" disabled={disabled} onClick={() => void connect(false, true)}>
                Allow native cover uploads
              </button>
            ) : null}
            <button type="button" className="announcements__button" disabled={disabled} onClick={() => void disconnect()} data-announcements-disconnect><Unplug aria-hidden="true" size={16} /> Disconnect</button>
          </>) : (
            <button type="button" className="announcements__button announcements__button--primary" disabled={disabled || !status.secretSaved} onClick={() => void connect()} data-announcements-connect>
              <Plug aria-hidden="true" size={16} /> Connect X account
            </button>
          )}
          {!connected && !status.secretSaved ? <span className="announcements__quiet">Save the app&apos;s keys first.</span> : null}
        </div>
      </Card>

      {!isDemo ? <Card title="Opportunities search" note="Find public X conversations using the connected account. A person runs each search; nothing posts." id="opportunities">
        {isAdmin ? <div className="announcements__fields">
          <label className="announcements__field">
            <span>Enable read-only X opportunity searches</span>
            <input type="checkbox" checked={draftOpportunities.enabled} disabled={disabled} onChange={(event) => patchOpportunities({ enabled: event.target.checked })} />
          </label>
          {draftOpportunities.enabled ? <>
            <label className="announcements__field"><span>Search budget per X billing cycle (USD)</span>
              <input type="number" min="0.000001" step="0.000001" value={draftOpportunities.budget ?? ""} disabled={disabled}
                onChange={(event) => patchOpportunities({ budget: event.target.value || null })} />
            </label>
            <label className="announcements__field"><span>X billing cycle start day (UTC)</span>
              <input type="number" min="1" max="31" step="1" value={draft.billingCycleDay ?? ""} disabled={disabled}
                onChange={(event) => patch({ billingCycleDay: event.target.value ? Number(event.target.value) : null })} />
            </label>
            <label className="announcements__field"><span>X post-read price (USD)</span>
              <input type="number" min="0.000001" step="0.000001" value={draftOpportunities.postPrice ?? ""} disabled={disabled}
                onChange={(event) => patchOpportunities({ postPrice: event.target.value || null })} />
            </label>
            <label className="announcements__field"><span>X user-read price (USD)</span>
              <input type="number" min="0.000001" step="0.000001" value={draftOpportunities.userPrice ?? ""} disabled={disabled}
                onChange={(event) => patchOpportunities({ userPrice: event.target.value || null })} />
            </label>
            <p className="announcements__quiet">Use the <a href={X_PRICING_URL}>current X prices</a>. The search allowance is separate from the announcements allowance and is not a limit on charges X bills outside this tool.</p>
          </> : null}
          {dirty ? <button type="button" className="announcements__button" disabled={disabled} onClick={() => void saveSettings()}>Save search settings</button> : null}
        </div> : null}
        {savedOpportunities.enabled && connected ? <>
          <label className="announcements__field">
            <span>X search query</span>
            <input value={opportunityQuery} maxLength={4096} onChange={(event) => setOpportunityQuery(event.target.value)} disabled={busy !== null} />
          </label>
          <OpportunityBriefFields disabled={busy !== null} onChange={setOpportunityBrief} />
          <button type="button" className="announcements__button" disabled={busy !== null || !opportunityQuery.trim() || incompleteBrief} onClick={() => void runOpportunitySearch()}>
            Search X (up to {formatMoney(worstSearchCost)} reserved)
          </button>
        </> : <p className="announcements__quiet">Search needs an active connection and enabled search settings.</p>}
        {capture ? <div className="announcements__actions">
          <strong>Last successful search: {Object.keys(capture.capture)[0]}</strong>
          <span>{capture.receipt.publicPosts} public posts. Estimated USD {capture.receipt.estimatedUsd}; reserved USD {capture.receipt.reservedUsd}.</span>
          {capture.runId ? <span>Search run: {capture.runId}</span> : null}
          {capture.candidate && capture.runId ? <RankedOpportunity key={capture.runId} candidate={capture.candidate} runId={capture.runId} api={api}
            onDecision={() => setDecisionRevision((value) => value + 1)} /> : null}
          {capture.candidateError ? <p role="status">{capture.candidateError}</p> :
            capture.candidate === null ? <p>No eligible sourced contribution on this search page.</p> : null}
          {Object.values(capture.capture).flatMap((page) => page.data).length ? <ul>
            {Object.values(capture.capture).flatMap((page) => page.data).filter((post) => /^[0-9]{1,20}$/.test(post.id)).map((post) =>
              <li key={post.id}><p>{post.text}</p>
                <div className="announcements__reply-actions">
                  {replyTarget !== post.id ? <a href={`https://x.com/i/web/status/${post.id}`} target="_blank" rel="noreferrer">Open post on X</a> : null}
                  <button type="button" className="announcements__button" aria-expanded={replyTarget === post.id}
                    onClick={() => setReplyTarget((current) => current === post.id ? null : post.id)}>
                    {replyTarget === post.id ? "Hide reply draft" : "Prepare reply"}
                  </button>
                </div>
                {replyTarget === post.id ? <OpportunityXReply key={post.id} targetPostId={post.id} draft={replyDrafts[post.id] ?? ""}
                  onDraftChange={(next) => setReplyDrafts((current) => ({ ...current, [post.id]: next }))} /> : null}
              </li>)}
          </ul> : null}
          {Object.values(capture.capture).some((page) => page.meta.more_available) ? <p>Showing one page. More posts may exist on X.</p> : null}
          <button type="button" className="announcements__button" onClick={downloadOpportunityCapture}>Download for offline matching</button>
        </div> : null}
        <OpportunityInbox api={api} revision={decisionRevision} />
        <OpportunitiesRunHistory api={api} revision={historyRevision} searchEnabled={savedOpportunities.enabled} />
      </Card> : null}

      <Card title="Mode" note="Everything is off until you turn it on." id="mode">
        <div className="announcements__choices" role="radiogroup" aria-label="Mode" data-announcements-modes>
          {MODE_OPTIONS.map((option) => {
            const Icon = MODE_ICON[option.value];
            const selected = draft.mode === option.value;
            return (
              <button type="button" role="radio" aria-checked={selected} key={option.value} className="announcements__choice" data-selected={selected ? "true" : "false"} data-mode={option.value}
                disabled={disabled} onClick={() => patch({ mode: option.value as AnnouncementMode })}>
                <Icon aria-hidden="true" size={18} />
                <strong>{option.label}</strong>
                <span>{option.detail}</span>
                {selected ? <span className="announcements__selected"><Check aria-hidden="true" size={14} /> Selected</span> : null}
              </button>
            );
          })}
        </div>
        {modeBlockers(draft.mode, draft, status).length ? (
          <ul className="announcements__blockers" data-announcements-blockers>
            {modeBlockers(draft.mode, draft, status).map((reason) => <li key={reason}><Ban aria-hidden="true" size={16} /> {reason}</li>)}
          </ul>
        ) : null}
        <button type="button" role="switch" aria-checked={draft.labelConfirmed} className="announcements__toggle" data-selected={draft.labelConfirmed ? "true" : "false"} disabled={disabled}
          onClick={() => patch({ labelConfirmed: !draft.labelConfirmed })} data-announcements-label>
          {draft.labelConfirmed ? <CircleCheck aria-hidden="true" size={18} /> : <CircleX aria-hidden="true" size={18} />}
          This account shows X&apos;s Automated label, managed by a person&apos;s account. <em>{draft.labelConfirmed ? "Confirmed" : "Not confirmed"}</em>
        </button>
      </Card>

      <Card title="Rules" note="Which Stories are announced. References never are." id="rules">
        <p className="announcements__quiet" data-announcements-rules-help>
          <ListChecks aria-hidden="true" size={14} /> {ANY_RULE_WORDS} Set a different star bar for each kind of Story by adding a rule. {NO_BACKLOG_WORDS} The star bar is never below {QUALITY_FLOOR_STARS}.
        </p>
        {draft.rules.length === 0 && draft.mode !== "off" ? (
          <p className="announcements__problem" role="alert" data-announcements-rules-needed><TriangleAlert aria-hidden="true" size={16} /> {RULES_NEEDED_WORDS}</p>
        ) : null}
        {draft.rules.length === 0 ? <p className="announcements__quiet" data-announcements-rules-empty>There are no rules, so nothing is announced.</p> : null}
        <ol className="announcements__rules" data-announcements-rules>
          {draft.rules.map((rule, index) => {
            const n = index + 1;
            return (
              <li className="announcements__rule" key={index} data-announcements-rule={n} aria-label={`Rule ${n}`}>
                <div className="announcements__rulehead">
                  <h4>Rule {n}</h4>
                  <span className="announcements__quiet" data-announcements-rule-words>{ruleWords(rule, sectionTitle)}</span>
                  {isAdmin ? (
                    <button type="button" className="announcements__button announcements__button--icon" disabled={disabled} aria-label={`Remove rule ${n}`} onClick={() => removeRule(index)} data-announcements-rule-remove>
                      <Trash2 aria-hidden="true" size={16} /> Remove
                    </button>
                  ) : null}
                </div>
                <div className="announcements__group">
                  <span className="announcements__label">Kinds of Story</span>
                  <div className="announcements__choices announcements__choices--row" data-announcements-types>
                    {STORY_TYPE_OPTIONS.map((option) => {
                      const selected = rule.storyTypes.includes(option.value);
                      return (
                        <button type="button" aria-pressed={selected} key={option.value} className="announcements__choice announcements__choice--small" data-selected={selected ? "true" : "false"} disabled={disabled}
                          onClick={() => patchRule(index, { storyTypes: toggled(rule.storyTypes, option.value) })}>
                          {selected ? <CircleCheck aria-hidden="true" size={16} /> : <CircleX aria-hidden="true" size={16} />} <strong>{option.label}</strong> <span>{selected ? "Announced" : "Not announced"}</span>
                        </button>
                      );
                    })}
                  </div>
                </div>
                <div className="announcements__group">
                  <span className="announcements__label" id={`ann-stars-${n}`}>Minimum star rating (never below {QUALITY_FLOOR_STARS})</span>
                  <div className="announcements__choices announcements__choices--row" role="radiogroup" aria-labelledby={`ann-stars-${n}`} data-announcements-stars>
                    {STAR_CHOICES.map((stars) => {
                      const selected = rule.minStars === stars;
                      return (
                        <button type="button" role="radio" aria-checked={selected} key={stars} className="announcements__choice announcements__choice--small" data-selected={selected ? "true" : "false"} disabled={disabled}
                          onClick={() => patchRule(index, { minStars: stars })}>
                          <Star aria-hidden="true" size={16} /> <strong>{stars} stars</strong>{selected ? <span className="announcements__selected"><Check aria-hidden="true" size={14} /> Selected</span> : null}
                        </button>
                      );
                    })}
                  </div>
                </div>
                <div className="announcements__group">
                  <span className="announcements__label">Sections {rule.sections.length === 0 ? "(all sections)" : ""}</span>
                  <div className="announcements__choices announcements__choices--row" data-announcements-sections>
                    {sections.map((section) => {
                      const selected = rule.sections.includes(section.id);
                      return (
                        <button type="button" aria-pressed={selected} key={section.id} className="announcements__choice announcements__choice--small" data-selected={selected ? "true" : "false"} disabled={disabled}
                          onClick={() => patchRule(index, { sections: toggled(rule.sections, section.id) })}>
                          {selected ? <CircleCheck aria-hidden="true" size={16} /> : null} <strong>{section.title}</strong>
                        </button>
                      );
                    })}
                    {sections.length === 0 ? <span className="announcements__quiet">This site has no sections.</span> : null}
                  </div>
                  <p className="announcements__quiet">Choose none to announce from every section.</p>
                </div>
                <p className="announcements__quiet announcements__effective" data-announcements-rule-effective><Clock aria-hidden="true" size={14} /> {effectiveFromWords(rule, saved.rules, draft.rules.slice(0, index))}</p>
              </li>
            );
          })}
        </ol>
        {isAdmin ? (
          <div className="announcements__actions">
            <button type="button" className="announcements__button" disabled={disabled} onClick={addRule} data-announcements-rule-add><Plus aria-hidden="true" size={16} /> Add a rule</button>
          </div>
        ) : null}
      </Card>

      <Card title="Review and timing" note="For posts on X when a Story is published." id="review">
        <div className="announcements__group">
          <span className="announcements__label" id="ann-review-choices">Review before posting</span>
          {isAdmin ? (
            <p className="announcements__status" data-announcements-review-current>
              {reviewProblem ? <TriangleAlert aria-hidden="true" size={18} /> : <ShieldCheck aria-hidden="true" size={18} />}
              <span><strong>Now:</strong> {reviewProblem ?? (shownReview ? currentReviewText(shownReview) : "Loading…")}</span>
            </p>
          ) : <p className="announcements__quiet" data-announcements-review-current>Only an admin sees and changes how posts are reviewed.</p>}
          <div className="announcements__choices" role="radiogroup" aria-labelledby="ann-review-choices" data-announcements-review>
            {REVIEW_OPTIONS.map((option) => {
              const Icon = REVIEW_ICON[option.value];
              const selected = chosenReview === option.value;
              return (
                <button type="button" role="radio" aria-checked={selected} key={option.value} className="announcements__choice" data-selected={selected ? "true" : "false"} data-review={option.value}
                  disabled={disabled || !shownReview} onClick={() => setChosenReview(option.value)}>
                  <Icon aria-hidden="true" size={18} />
                  <strong>{option.label}</strong>
                  <span>{option.detail}</span>
                  {selected ? <span className="announcements__selected"><Check aria-hidden="true" size={14} /> Selected</span> : null}
                </button>
              );
            })}
          </div>
          {isAdmin ? (
            <label className="announcements__field">
              <span>Why (kept with the change; optional)</span>
              <input value={reviewReason} onChange={(event) => setReviewReason(event.target.value)} disabled={disabled || !shownReview} placeholder={DEFAULT_REVIEW_REASON} maxLength={300} data-announcements-review-reason />
            </label>
          ) : null}
        </div>
        <div className="announcements__group">
          <span className="announcements__label" id="ann-timing">Timing</span>
          <p className="announcements__timing" role="group" aria-labelledby="ann-timing" data-announcements-timing>
            <span>Post</span>
            <input type="number" min="0" step="1" inputMode="numeric" value={timing.windowMinutes} disabled={disabled} aria-label="Minutes after the draft is made"
              aria-invalid={timingProblem(timing) ? true : undefined} onChange={(event) => setTiming({ ...timing, windowMinutes: event.target.value })} data-announcements-window />
            <span>minutes after the draft is made; lock</span>
            <input type="number" min="0" step="1" inputMode="numeric" value={timing.lockLeadMinutes} disabled={disabled} aria-label="Minutes before it posts that it locks"
              aria-invalid={timingProblem(timing) ? true : undefined} onChange={(event) => setTiming({ ...timing, lockLeadMinutes: event.target.value })} data-announcements-lock-lead />
            <span>minutes before it posts.</span>
          </p>
          {inheritedTimingText(saved.editWindows) ? <p className="announcements__quiet" data-announcements-timing-inherited>{inheritedTimingText(saved.editWindows)}</p> : null}
          {timingProblem(timing) ? <p className="announcements__problem" role="alert" data-announcements-timing-problem><TriangleAlert aria-hidden="true" size={16} /> {timingProblem(timing)}</p> : null}
          <p className="announcements__quiet" data-announcements-timing-explain>{timingExplanation(timing)}</p>
        </div>
        {isAdmin ? (
          <div className="announcements__actions">
            <button type="button" className="announcements__button announcements__button--primary" data-announcements-review-save
              disabled={busy !== null || Boolean(timingProblem(timing)) || !((chosenReview !== null && chosenReview !== (shownReview?.chosen?.approval ?? null)) || timingChanged(saved.editWindows, timing))}
              onClick={() => void saveReviewAndTiming()}>
              <Save aria-hidden="true" size={16} /> Save review and timing
            </button>
            <span className="announcements__quiet">Saved on its own, not with Save settings below.</span>
          </div>
        ) : null}
      </Card>

      <Card title="Budget and prices" note="Set the same limit in X's billing page." id="budget">
        <label className="announcements__field announcements__field--narrow">
          <span>Budget per X billing cycle (US dollars)</span>
          <input type="number" min="0" step="any" inputMode="decimal" value={draft.budget ?? ""} disabled={disabled} data-announcements-budget
            onChange={(event) => patch({ budget: event.target.value === "" ? null : Number(event.target.value) })} />
        </label>
        <p className="announcements__quiet">Announcements pause on their own before a post would pass this. There is no default: it depends on your wallet.</p>
        <dl className="announcements__facts" data-announcements-spend>
          <div><dt>This cycle</dt><dd data-announcements-standing>{spend?.standing ?? spendProblem ?? "No budget or billing day entered yet"}</dd></div>
          <div><dt>Posts we counted this cycle</dt><dd data-announcements-post-count>{spend?.postCount ?? (spendProblem ? "unknown" : "none yet")}</dd></div>
          <div><dt>Suggested budget</dt><dd data-announcements-suggestion>{spend?.suggestion?.sentence ?? "Enter the prices to see a suggestion from your own pace"}</dd></div>
        </dl>
        <p className="announcements__quiet">The suggestion is your pace, never a limit. Compare our count with X&apos;s count under Connected account.</p>
        <table className="announcements__prices" data-announcements-prices>
          <caption>X&apos;s prices as of {formatDate(draft.prices.asOf)}. <a href={X_PRICING_URL} target="_blank" rel="noreferrer">X&apos;s price list</a></caption>
          <thead><tr><th scope="col">What</th><th scope="col">Price (US dollars)</th></tr></thead>
          <tbody>
            {PRICE_FIELDS.map((field) => (
              <tr key={field.key}>
                <th scope="row">{field.label}</th>
                <td><input aria-label={`${field.label} price`} type="number" min="0" step="any" value={draft.prices[field.key]} disabled={disabled}
                  onChange={(event) => patch({ prices: { ...draft.prices, [field.key]: Number(event.target.value) } })} data-price={field.key} /> <span className="announcements__quiet">{formatMoney(draft.prices[field.key])}</span></td>
              </tr>
            ))}
          </tbody>
        </table>
        <label className="announcements__field announcements__field--narrow">
          <span>Media upload price (US dollars, only if confirmed)</span>
          <input aria-label="Media upload price" type="number" min="0" step="any" inputMode="decimal" value={draft.prices.mediaUpload ?? ""} disabled={disabled}
            onChange={(event) => patch({ prices: { ...draft.prices, mediaUpload: event.target.value === "" ? null : Number(event.target.value) } })} data-price="mediaUpload" />
        </label>
        <p className="announcements__quiet">X&apos;s published price list does not state a separate upload price. Leave this blank until you confirm billing; native-cover announcements stay blocked without a configured price.</p>
        <label className="announcements__field">
          <input type="checkbox" checked={Boolean(draft.requireNativeImage)} disabled={disabled}
            onChange={(event) => patch({ requireNativeImage: event.target.checked })} data-announcements-require-native-image />
          <span>Require the validated Story cover as a native X image</span>
        </label>
        {draft.requireNativeImage && !hasMediaPermission(status?.scopes) ? <p className="announcements__problem" role="alert">Choose “Allow native cover uploads” in Connected account and approve the permission to upload media at X before saving this setting. The current connection is not replaced unless X returns the same account.</p> : null}
        <label className="announcements__field">
          <input type="checkbox" checked={Boolean(draft.articleThreads)} disabled={disabled}
            onChange={(event) => patch({ articleThreads: event.target.checked })} data-announcements-article-threads />
          <span>Announce Articles as illustrated threads (a Post keeps its one post)</span>
        </label>
        {draft.articleThreads && draft.prices.mediaUpload == null ? <p className="announcements__problem" role="alert">Set a checked media-upload price before saving this setting; every picture in a thread is an upload.</p> : null}
        {draft.articleThreads && draft.mode === "on" && status?.capabilities?.articleThreads !== true ? <p className="announcements__problem" role="alert">This site&apos;s announcement sender cannot post threads yet, so Articles cannot be announced as threads with announcements On.</p> : null}
        {draft.articleThreads && draft.mode === "on" && !hasMediaPermission(status?.scopes) ? <p className="announcements__problem" role="alert">Choose “Allow native cover uploads” in Connected account and approve the permission to upload media at X before turning announcements On with threads.</p> : null}
        <label className="announcements__field announcements__field--narrow">
          <span>Date you copied the prices from X</span>
          <input type="date" value={draft.prices.asOf} disabled={disabled} onChange={(event) => patch({ prices: { ...draft.prices, asOf: event.target.value } })} data-announcements-prices-date />
        </label>
      </Card>

      {isAdmin ? (
        <div className="announcements__savebar" data-announcements-savebar>
          <span className="announcements__quiet" data-announcements-dirty>{dirty ? "You have changes that are not saved." : "Everything shown is saved."}</span>
          <button type="button" className="announcements__button announcements__button--primary" disabled={!dirty || busy !== null} onClick={() => void saveSettings()} data-announcements-save>
            <Save aria-hidden="true" size={16} /> Save settings
          </button>
        </div>
      ) : null}

      <Card title="Announcements" note="Where each Story was announced, one line for each channel." id="list">
        <AnnouncementsList door={door} editHref={(line) => getNewsroomNavHref(newsroomHref("announcements", encodeURIComponent(line.id)), isDemo)} />
      </Card>
    </div>
  );
}

function Heading() {
  return (
    <header className="announcements__heading">
      <h2><Megaphone aria-hidden="true" size={24} /> Announcements</h2>
      <p>Post on your publication&apos;s X account when a Story meets the bar you set.</p>
    </header>
  );
}

function Card({ title, note, id, children }: { title: string; note: string; id: string; children: ReactNode }) {
  return (
    <section className="announcements__card" data-announcements-section={id} aria-labelledby={`ann-${id}`}>
      <header><h3 id={`ann-${id}`}>{title}</h3><span>{note}</span></header>
      {children}
    </section>
  );
}
