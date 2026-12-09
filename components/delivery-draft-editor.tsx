"use client";
import "./delivery-draft-editor.css";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ArrowLeft, CircleCheck, CircleHelp, CircleX, History, Link2, Lock, Pencil, Save, TriangleAlert } from "lucide-react";
import { buttonVariants, Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { channelName, type AnnouncementsDoor } from "../lib/announcement-lines";
import { announcementsDoor } from "../lib/announcements-door-client";
import { announcementsWriteDoor, type AnnouncementsWriteDoor } from "../lib/announcements-write-door-client";
import { formatWhen } from "../lib/announcements-model";
import { createDemoDraftStore } from "../lib/delivery-editor-demo";
import {
  deliveryParts, deliveryTitle, loadDelivery, loadVersionText, ownerMark, ownerWords, previewWords, saveWords,
  type Loaded, type Previewed, type VersionLine,
} from "../lib/delivery-editor";
import { isLocalPreviewEnabled } from "../lib/local-preview";
import { newsroomHref } from "../lib/newsroom-base-path";
import { getNewsroomNavHref } from "../lib/newsroom-nav";
import { SITE_BRAND } from "../lib/site-brand";
import { cn } from "../lib/utils";
import { MarkIcon } from "./announcement-marks";
import { NewsDeskAccessGate } from "./newsroom-access-gate";
import { useOptionalNewsDeskClient } from "./news-desk-client-provider";
import { articlesAccessBlocked } from "./newsroom-articles-view";
import { NewsroomOpsShell } from "./newsroom-ops-shell";

const PREVIEW_DELAY_MS = 250;

type Notice = { kind: "saved" | "unchanged" | "stale" | "refused"; text: string } | null;
type PreviewState = { status: "empty" } | { status: "loading" } | { status: "problem"; text: string } | { status: "ready"; value: Previewed };

declare global {
  interface Window {
    /** The demo workspace only: a second editor's save, for the stale-save check. Not present on a real site. */
    __papyrusDemoDeliveries?: { saveAs(delivery: string, by: string, text: string): number };
  }
}

function CheckLine({ name, passed, problems }: { name: string; passed: boolean; problems: string[] }) {
  return (
    <li className="dde-check" data-preview-check={name} data-passed={String(passed)}>
      <span className="dde-check__head">
        {passed ? <CircleCheck aria-hidden="true" size={14} /> : <CircleX aria-hidden="true" size={14} />}
        <strong>{name === "length" ? "Length" : name === "rules" ? "Writing rules" : name}</strong>
        <span>{passed ? "Passed" : "Failed"}</span>
      </span>
      {problems.map((problem) => <span className="dde-check__problem" key={problem}>{problem}</span>)}
    </li>
  );
}

function ChannelRendering({ shown }: { shown: Previewed }) {
  const { rendering } = shown;
  return (
    <div className="dde-render" data-preview-kind={rendering.kind}>
      {rendering.kind === "x" ? (
        <>
          <p className="dde-render__meter" data-preview-words data-over={String(Boolean(rendering.over))}>
            {rendering.over ? <TriangleAlert aria-hidden="true" size={14} /> : <CircleCheck aria-hidden="true" size={14} />}
            <span>X weight {rendering.words}</span>
          </p>
          <div className="dde-post" data-preview-post>{rendering.lines.map((line, index) => <p key={index}>{line || " "}</p>)}</div>
          {rendering.card ? <p className="dde-render__quiet" data-preview-card><Link2 aria-hidden="true" size={14} /> Card shown for {rendering.card}</p> : <p className="dde-render__quiet" data-preview-card>No link, so no card.</p>}
        </>
      ) : rendering.kind === "email" ? (
        <dl className="dde-email" data-preview-words>
          <dt>Subject</dt><dd data-preview-subject>{rendering.subject || "No subject"}</dd>
          <dt>Preview line</dt><dd data-preview-line>{rendering.preview || "No preview line"}</dd>
          {rendering.url ? <><dt>Links to</dt><dd>{rendering.url}</dd></> : null}
        </dl>
      ) : (
        <>
          <p className="dde-render__quiet" data-preview-words><CircleHelp aria-hidden="true" size={14} /> {rendering.words}</p>
          <div className="dde-post" data-preview-post>{rendering.lines.map((line, index) => <p key={index}>{line || " "}</p>)}</div>
        </>
      )}
    </div>
  );
}

function PreviewPanel({ state, channel }: { state: PreviewState; channel: string }) {
  return (
    <section className="dde-panel" aria-label={`${channelName(channel)} preview`} data-draft-preview>
      <h2 className="dde-panel__title">How {channelName(channel)} shows it</h2>
      {state.status === "empty" ? <p className="dde-quiet" data-preview-empty>There are no words to show yet. Write some and the preview follows.</p> : null}
      {state.status === "loading" ? <p className="dde-quiet" data-preview-loading>Reading the preview…</p> : null}
      {state.status === "problem" ? <p className="dde-problem" role="alert" data-preview-problem><TriangleAlert aria-hidden="true" size={14} /> {state.text}</p> : null}
      {state.status === "ready" ? (
        <>
          <ChannelRendering shown={state.value} />
          <h3 className="dde-panel__sub">Checks that apply</h3>
          <p className="dde-verdict" data-preview-verdict={state.value.passed ? "passed" : "failed"}>
            {state.value.passed ? <CircleCheck aria-hidden="true" size={14} /> : <CircleX aria-hidden="true" size={14} />}
            {state.value.passed ? "Every check passed" : "A check failed: this draft would not go as written"}
          </p>
          <ul className="dde-checks">{state.value.checks.map((check) => <CheckLine key={check.name} {...check} />)}</ul>
          {state.value.findings.filter((finding) => finding.severity !== "error").map((finding) => (
            <p className="dde-quiet" key={`${finding.guideline}:${finding.message}`} data-preview-warning><TriangleAlert aria-hidden="true" size={14} /> Warning, {finding.guideline}: {finding.message}</p>
          ))}
          {state.value.notChecked.length ? (
            <ul className="dde-checks" data-preview-not-checked>
              {state.value.notChecked.map((item) => <li className="dde-check" key={item.guideline}><span className="dde-check__head"><CircleHelp aria-hidden="true" size={14} /><strong>{item.guideline}</strong><span>Not checked here: {item.reason}</span></span></li>)}
            </ul>
          ) : null}
          <p className="dde-quiet" data-preview-rules>
            Rule files read: {state.value.applied.length ? state.value.applied.map((rule) => `${rule.name} (${rule.scope ?? "publication"})`).join(", ") : "none for this channel"}.
          </p>
        </>
      ) : null}
    </section>
  );
}

function VersionsPanel({ loaded, onUse }: { loaded: Loaded; onUse: (version: number) => void }) {
  return (
    <section className="dde-panel" aria-label="Versions" data-draft-versions>
      <h2 className="dde-panel__title"><History aria-hidden="true" size={16} /> Versions</h2>
      {loaded.lockedVersion ? <p className="dde-quiet" data-draft-locked><Lock aria-hidden="true" size={14} /> Version {loaded.lockedVersion} is locked to go.</p> : null}
      {loaded.versions.length === 0 ? <p className="dde-quiet">No words have been saved yet.</p> : null}
      <ul className="dde-versions">
        {loaded.versions.map((entry: VersionLine) => {
          const pinned = entry.blocks.filter((block) => block.pinned).length;
          return (
            <li className="dde-version" key={entry.number} data-version={entry.number} data-owner={entry.owner}>
              <span className="dde-version__head">
                <strong>Version {entry.number}</strong>
                {entry.number === loaded.version ? <span className="dde-tag">Newest</span> : null}
                <span className="dde-version__who"><MarkIcon mark={ownerMark(entry)} /> {ownerWords(entry)}</span>
              </span>
              <span className="dde-quiet">{formatWhen(entry.at)}{entry.replaces ? `, replaced version ${entry.replaces}` : ""}{pinned ? `, ${pinned} ${pinned === 1 ? "block" : "blocks"} pinned` : ""}</span>
              <button type="button" className="dde-link" onClick={() => onUse(entry.number)} data-version-use>Use these words</button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

/**
 * The draft editor for one Delivery: its words, the way the channel will show them beside the checks that apply, and the versions kept. A save names the version read and makes the
 * next one; one the Delivery has moved past is refused in plain words and the words typed stay. It reads when it opens and as the words change, and never subscribes to anything.
 */
export function DeliveryDraftEditor({ deliveryId, demo }: { deliveryId: string; demo: boolean }) {
  const session = useOptionalNewsDeskClient();
  const previewMode = demo || isLocalPreviewEnabled();
  const blocked = !previewMode && articlesAccessBlocked(session?.shell.phase);
  const store = useMemo(() => (previewMode ? createDemoDraftStore() : null), [previewMode]);
  const door: AnnouncementsDoor = store ? store.read : announcementsDoor;
  const writeDoor: AnnouncementsWriteDoor = store ? store.write : announcementsWriteDoor;
  useEffect(() => {
    if (!store) return undefined;
    window.__papyrusDemoDeliveries = { saveAs: store.saveAs };
    return () => { delete window.__papyrusDemoDeliveries; };
  }, [store]);

  const parts = deliveryParts(deliveryId);
  const channel = parts?.channel ?? "";
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [base, setBase] = useState<{ version: number; text: string }>({ version: 0, text: "" });
  const [notice, setNotice] = useState<Notice>(null);
  const [saving, setSaving] = useState(false);
  const [preview, setPreview] = useState<PreviewState>({ status: "loading" });
  const live = useRef(true);
  const asked = useRef(0);
  useEffect(() => { live.current = true; return () => { live.current = false; }; }, []);

  const open = useCallback(async () => {
    try {
      const answer = await loadDelivery(door, deliveryId);
      if (!live.current) return null;
      setLoaded(answer);
      setBase({ version: answer.version, text: answer.text });
      setText(answer.text);
      setProblem(null);
      return answer;
    } catch (error) {
      if (live.current) setProblem(`This draft could not be read. ${error instanceof Error ? error.message : ""}`.trim());
      return null;
    }
  }, [door, deliveryId]);
  useEffect(() => { void open(); }, [open]);

  useEffect(() => {
    if (!loaded) return undefined;
    if (!text.trim()) { setPreview({ status: "empty" }); return undefined; }
    const ticket = ++asked.current;
    setPreview((current) => (current.status === "ready" ? current : { status: "loading" }));
    const timer = setTimeout(() => {
      previewWords(door, deliveryId, text).then(
        (value) => { if (live.current && ticket === asked.current) setPreview({ status: "ready", value }); },
        (error) => { if (live.current && ticket === asked.current) setPreview({ status: "problem", text: `The preview could not be read. ${error instanceof Error ? error.message : ""}`.trim() }); },
      );
    }, PREVIEW_DELAY_MS);
    return () => clearTimeout(timer);
  }, [door, deliveryId, loaded, text]);

  const dirty = text !== base.text;

  const save = async (replaces: number) => {
    setSaving(true);
    setNotice(null);
    const outcome = await saveWords(writeDoor, deliveryId, replaces, text, formatWhen);
    if (!live.current) return;
    setSaving(false);
    if (outcome.kind === "saved") {
      const answer = await loadDelivery(door, deliveryId).catch(() => null);
      if (!live.current) return;
      if (answer) { setLoaded(answer); setBase({ version: answer.version, text }); }
      setNotice({ kind: "saved", text: `Saved as version ${outcome.version}. The words are yours now: a later machine redraft keeps them.` });
    } else if (outcome.kind === "unchanged") {
      setNotice({ kind: "unchanged", text: `Nothing changed: these are the words of version ${outcome.version}.` });
    } else {
      setNotice({ kind: outcome.kind, text: outcome.message });
    }
  };

  const openVersion = async (version: number) => {
    try {
      const words = await loadVersionText(door, deliveryId, version);
      if (!live.current) return;
      setText(words);
      setNotice(null);
    } catch (error) {
      if (live.current) setNotice({ kind: "refused", text: `Version ${version} could not be read. ${error instanceof Error ? error.message : ""}`.trim() });
    }
  };

  const rebaseAndSave = async () => {
    const answer = await open();
    if (!answer) return;
    setText(text);   // `open` replaced the words with the newest version's; the person's own words stay in the editor
    await save(answer.version);
  };
  const openNewest = async () => { setNotice(null); await open(); };

  const listHref = getNewsroomNavHref(newsroomHref("administration", "announcements"), demo);
  const body = (() => {
    if (problem) {
      return (
        <div className="dde" data-draft-editor>
          <p className="dde-problem" role="alert" data-draft-problem><TriangleAlert aria-hidden="true" size={14} /> {problem}</p>
          <Link className={cn(buttonVariants({ variant: "outline", size: "sm" }))} href={listHref}>Back to announcements</Link>
        </div>
      );
    }
    if (!loaded) return <p className="dde-quiet" role="status" aria-busy="true" data-draft-loading>Reading the draft…</p>;
    return (
      <div className="dde" data-draft-editor data-delivery={deliveryId}>
        <div className="dde-toolbar">
          <Link aria-label="Back to announcements" className={cn(buttonVariants({ variant: "ghost", size: "sm" }), "px-2")} href={listHref}>
            <ArrowLeft aria-hidden="true" /> Announcements
          </Link>
        </div>
        <header className="dde-head">
          <h1 data-draft-title>{deliveryTitle(deliveryId)}</h1>
          <p className="dde-quiet" data-draft-state>
            {loaded.version ? `Version ${loaded.version}` : "No words yet"}
            {loaded.versions[0] ? <> · <MarkIcon mark={ownerMark(loaded.versions[0])} /> {ownerWords(loaded.versions[0])}</> : null}
          </p>
        </header>
        <div className="dde-grid">
          <section className="dde-panel" aria-label="Words">
            <h2 className="dde-panel__title"><Pencil aria-hidden="true" size={16} /> Words</h2>
            <label className="dde-field">
              <span className="dde-field__label">The words of this draft</span>
              <Textarea data-draft-text rows={10} value={text} onChange={(event) => { setText(event.target.value); setNotice(null); }} spellCheck />
            </label>
            <p className="dde-quiet" data-draft-dirty={String(dirty)}>
              {dirty ? <><Pencil aria-hidden="true" size={14} /> Unsaved changes. Saving makes version {base.version + 1}, which replaces version {base.version}.</> : <><CircleCheck aria-hidden="true" size={14} /> These are the words of version {base.version}.</>}
            </p>
            <div className="dde-actions">
              <Button type="button" data-draft-save disabled={!dirty || saving} onClick={() => void save(base.version)}>
                <Save aria-hidden="true" data-icon="inline-start" /> {saving ? "Saving…" : "Save new version"}
              </Button>
              <Button type="button" variant="outline" disabled={!dirty || saving} onClick={() => { setText(base.text); setNotice(null); }} data-draft-revert>Discard changes</Button>
            </div>
            {notice ? (
              <div className={cn("dde-notice", `dde-notice--${notice.kind}`)} role={notice.kind === "saved" || notice.kind === "unchanged" ? "status" : "alert"} data-draft-message={notice.kind}>
                <p>{notice.kind === "saved" || notice.kind === "unchanged" ? <CircleCheck aria-hidden="true" size={14} /> : <TriangleAlert aria-hidden="true" size={14} />} {notice.text}</p>
                {notice.kind === "stale" ? (
                  <p className="dde-actions">
                    <Button type="button" variant="outline" size="sm" onClick={() => void openNewest()} data-draft-open-newest>Open the newest version</Button>
                    <Button type="button" variant="outline" size="sm" onClick={() => void rebaseAndSave()} data-draft-keep-mine>Keep my words and save them as the next version</Button>
                  </p>
                ) : null}
              </div>
            ) : null}
          </section>
          <PreviewPanel state={preview} channel={channel} />
        </div>
        <VersionsPanel loaded={loaded} onUse={(version) => void openVersion(version)} />
      </div>
    );
  })();

  if (blocked) return <NewsDeskAccessGate shell={session?.shell ?? null} />;
  return (
    <NewsroomOpsShell activeTab="administration" appTitle={SITE_BRAND.appTitle} backHref="/" backLabel={SITE_BRAND.backToHomeLabel} demo={demo} pageTitle={deliveryTitle(deliveryId)}>
      {body}
    </NewsroomOpsShell>
  );
}
