"use client";

import { Check, CircleCheck, Copy, KeyRound, Plug, Save, TriangleAlert, Unplug } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import type { AnnouncementsApi } from "../lib/announcements-client";
import {
  LINKEDIN_STATE_STORAGE_KEY, failureText, formatWhen, linkedInCallbackUrl, linkedInConnectionWords, linkedInSetupSteps,
  type AnnouncementFailure, type LinkedInStatus,
} from "../lib/announcements-model";
import { getPublicNewsroomBasePath } from "../lib/newsroom-base-path";

type Message = { kind: "ok" | "problem"; text: string } | null;
const isFailure = (value: { ok: boolean }): value is AnnouncementFailure => value.ok === false;

function Card({ title, note, id, children }: { title: string; note: string; id: string; children: ReactNode }) {
  return (
    <section className="announcements__card" data-announcements-section={id} aria-labelledby={`ann-${id}`}>
      <header><h3 id={`ann-${id}`}>{title}</h3><span>{note}</span></header>
      {children}
    </section>
  );
}

/**
 * The LinkedIn part of the Announcements panel: the redirect address to register (shown first, copyable), the app's keys (the secret is write-only),
 * who posts (a Company Page by its number, or the member who signs in), and Connect / Disconnect. Every control is an ordinary form control,
 * so the whole setup works on a phone or tablet with no terminal.
 */
export function LinkedInSection({ api, isAdmin, isDemo }: { api: AnnouncementsApi; isAdmin: boolean; isDemo: boolean }) {
  const live = useRef(true);
  useEffect(() => { live.current = true; return () => { live.current = false; }; }, []);
  const [status, setStatus] = useState<LinkedInStatus | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [message, setMessage] = useState<Message>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [clientId, setClientId] = useState("");
  const [clientSecret, setClientSecret] = useState("");
  const [replacing, setReplacing] = useState(false);
  const [authorType, setAuthorType] = useState<"organization" | "person">("organization");
  const [authorId, setAuthorId] = useState("");
  const [copied, setCopied] = useState(false);
  const callback = useMemo(() => linkedInCallbackUrl(typeof window === "undefined" ? "https://your-site.example" : window.location.origin, getPublicNewsroomBasePath()), []);

  const load = useCallback(async () => {
    const result = await api<{ status: LinkedInStatus }>("announcementsLinkedInStatus");
    if (!live.current) return;
    if (isFailure(result)) { setProblem(failureText(result)); return; }
    setProblem(null);
    setStatus(result.status);
    setAuthorType(result.status.authorType);
    setAuthorId(result.status.authorId ?? "");
    setClientId((typed) => typed || result.status.clientId || "");
  }, [api]);
  useEffect(() => { void load(); }, [load]);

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

  if (problem) return <Card title="LinkedIn" note="Post on your LinkedIn page." id="linkedin"><p role="alert" className="announcements__quiet" data-linkedin-problem>{problem}</p></Card>;
  if (!status) return <Card title="LinkedIn" note="Post on your LinkedIn page." id="linkedin"><p className="announcements__quiet">Loading…</p></Card>;

  const disabled = !isAdmin || busy !== null;
  const connected = status.connection === "connected";
  const pageNumberOk = /^\d+$/.test(authorId.trim());
  const authorChanged = authorType !== status.authorType || (authorType === "organization" && authorId.trim() !== (status.authorId ?? ""));
  const authorReady = authorType === "person" || pageNumberOk;

  const copyCallback = async () => {
    await navigator.clipboard.writeText(callback);
    setCopied(true);
    window.setTimeout(() => { if (live.current) setCopied(false); }, 2000);
  };
  const saveApp = () => act("app", async () => {
    const result = await api("announcementsLinkedInSaveApp", { clientId: clientId.trim(), clientSecret });
    if (isFailure(result)) return { kind: "problem", text: failureText(result) };
    setClientSecret("");
    setReplacing(false);
    await load();
    return { kind: "ok", text: "Secret saved. It is stored encrypted and will not be shown again." };
  });
  const saveAuthor = () => act("author", async () => {
    const result = await api("announcementsLinkedInSetAuthor", { authorType, ...(authorType === "organization" ? { authorId: authorId.trim() } : {}) });
    if (isFailure(result)) return { kind: "problem", text: failureText(result) };
    await load();
    return { kind: "ok", text: authorType === "organization" ? "Saved. Posts will go to that Company Page." : "Saved. Posts will go to your own LinkedIn profile." };
  });
  const connect = () => act("connect", async () => {
    const begun = await api<{ authorizeUrl: string; state: string }>("announcementsLinkedInBegin", { redirectUri: callback });
    if (isFailure(begun)) return { kind: "problem", text: failureText(begun) };
    if (isDemo) {
      await api("announcementsLinkedInComplete", { code: "demo", state: begun.state, redirectUri: callback });
      await load();
      return { kind: "ok", text: "Connected in the demo. No real account was contacted." };
    }
    window.sessionStorage.setItem(LINKEDIN_STATE_STORAGE_KEY, begun.state);
    window.location.assign(begun.authorizeUrl);
    return { kind: "ok", text: "Opening LinkedIn…" };
  });
  const disconnect = () => act("disconnect", async () => {
    const result = await api("announcementsLinkedInDisconnect");
    if (isFailure(result)) return { kind: "problem", text: failureText(result) };
    await load();
    return { kind: "ok", text: "Disconnected. The stored token was deleted." };
  });

  return (
    <div data-announcements-linkedin>
      {message ? <p className="announcements__notice" data-kind={message.kind} role="status" data-linkedin-message>{message.kind === "ok" ? <Check aria-hidden="true" size={18} /> : <TriangleAlert aria-hidden="true" size={18} />} {message.text}</p> : null}

      <Card title="Set up your LinkedIn page" note="A short guide. Do it on any device." id="linkedin-setup">
        <p>Papyrus can post a Story&apos;s link card on your publication&apos;s LinkedIn Company Page, or on your own profile. You need a LinkedIn developer app with the Community Management API.</p>
        <ol className="announcements__steps" data-linkedin-steps>
          {linkedInSetupSteps(callback).map((step) => (
            <li key={step.text}>
              {step.text}
              {step.copy ? (
                <span className="announcements__copy">
                  <code data-linkedin-callback-url>{step.copy}</code>
                  <button type="button" className="announcements__button" onClick={() => void copyCallback()} data-linkedin-copy>
                    {copied ? <><Check aria-hidden="true" size={16} /> Copied</> : <><Copy aria-hidden="true" size={16} /> Copy</>}
                  </button>
                </span>
              ) : null}
            </li>
          ))}
        </ol>
      </Card>

      <Card title="LinkedIn app" note="Your own developer app." id="linkedin-app">
        <div className="announcements__fields">
          <label className="announcements__field">
            <span>Client ID</span>
            <input value={clientId} onChange={(event) => setClientId(event.target.value)} disabled={disabled} autoComplete="off" spellCheck={false} data-linkedin-client-id />
          </label>
          {status.secretSaved && !replacing ? (
            <div className="announcements__field" data-linkedin-secret-saved>
              <span>Client secret</span>
              <p className="announcements__saved"><CircleCheck aria-hidden="true" size={18} /> Secret saved{status.secretSavedAt ? `, ${formatWhen(status.secretSavedAt)}` : ""}. It is not shown again.</p>
              <button type="button" className="announcements__button" disabled={disabled} onClick={() => setReplacing(true)} data-linkedin-replace-secret><KeyRound aria-hidden="true" size={16} /> Replace secret</button>
            </div>
          ) : (
            <label className="announcements__field">
              <span>Client secret</span>
              <input type="password" value={clientSecret} onChange={(event) => setClientSecret(event.target.value)} disabled={disabled} autoComplete="new-password" spellCheck={false} placeholder="Paste it here once" data-linkedin-secret-input />
            </label>
          )}
        </div>
        {!status.secretSaved || replacing ? (
          <div className="announcements__actions">
            <button type="button" className="announcements__button announcements__button--primary" disabled={disabled || !clientId.trim() || !clientSecret.trim()} onClick={() => void saveApp()} data-linkedin-save-app>
              <Save aria-hidden="true" size={16} /> Save keys
            </button>
            {replacing ? <button type="button" className="announcements__button" onClick={() => { setReplacing(false); setClientSecret(""); }}>Cancel</button> : null}
          </div>
        ) : null}
      </Card>

      <Card title="Who posts" note="A Company Page, or you as a member." id="linkedin-author">
        <fieldset className="announcements__fields" disabled={disabled} data-linkedin-author>
          <label className="announcements__field">
            <span><input type="radio" name="linkedin-author" checked={authorType === "organization"} onChange={() => setAuthorType("organization")} data-linkedin-author-organization /> Company Page</span>
          </label>
          {authorType === "organization" ? (
            <label className="announcements__field">
              <span>Page ID number</span>
              <input value={authorId} onChange={(event) => setAuthorId(event.target.value)} inputMode="numeric" pattern="[0-9]*" autoComplete="off" spellCheck={false} placeholder="The number in linkedin.com/company/<number>/admin" data-linkedin-page-id />
            </label>
          ) : null}
          <label className="announcements__field">
            <span><input type="radio" name="linkedin-author" checked={authorType === "person"} onChange={() => setAuthorType("person")} data-linkedin-author-person /> Me, as a member</span>
          </label>
        </fieldset>
        {authorType === "organization" && authorId.trim() && !pageNumberOk ? <p className="announcements__quiet" role="alert">The page ID is the number only.</p> : null}
        <div className="announcements__actions">
          <button type="button" className="announcements__button announcements__button--primary" disabled={disabled || !authorChanged || !authorReady} onClick={() => void saveAuthor()} data-linkedin-save-author>
            <Save aria-hidden="true" size={16} /> Save
          </button>
        </div>
      </Card>

      <Card title="LinkedIn connection" note="The account the site posts from." id="linkedin-account">
        <p className="announcements__status" data-linkedin-connection data-connection={status.connection}>
          {connected ? <CircleCheck aria-hidden="true" size={20} /> : status.connection === "needs_reconnecting" ? <TriangleAlert aria-hidden="true" size={20} /> : <Unplug aria-hidden="true" size={20} />}
          <strong>{linkedInConnectionWords(status)}</strong>
        </p>
        {status.warning ? <p className="announcements__quiet" role="status" data-linkedin-warning>{status.warning}</p> : null}
        {status.connection !== "not_connected" ? (
          <dl className="announcements__facts" data-linkedin-facts>
            <div><dt>Permissions</dt><dd>{status.scopes.length ? status.scopes.join(", ") : "none"}</dd></div>
            <div><dt>Connected</dt><dd>{formatWhen(status.connectedAt)}</dd></div>
            <div><dt>Access ends</dt><dd>{status.refreshesItself ? "Renews itself" : formatWhen(status.accessExpiresAt)}</dd></div>
            <div><dt>Refresh health</dt><dd>{status.refreshHealth.healthy ? "Healthy" : `Not healthy${status.refreshHealth.error ? `: ${status.refreshHealth.error}` : ""}`}</dd></div>
          </dl>
        ) : null}
        <div className="announcements__actions">
          {connected ? (
            <button type="button" className="announcements__button" disabled={disabled} onClick={() => void disconnect()} data-linkedin-disconnect><Unplug aria-hidden="true" size={16} /> Disconnect</button>
          ) : (
            <button type="button" className="announcements__button announcements__button--primary" disabled={disabled || !status.secretSaved || !(status.authorType === "person" || status.authorId)} onClick={() => void connect()} data-linkedin-connect>
              <Plug aria-hidden="true" size={16} /> Connect LinkedIn
            </button>
          )}
          {!connected && !status.secretSaved ? <span className="announcements__quiet">Save the app&apos;s keys first.</span> : null}
          {!connected && status.secretSaved && status.authorType === "organization" && !status.authorId ? <span className="announcements__quiet">Save the Company Page ID first.</span> : null}
        </div>
      </Card>
    </div>
  );
}
