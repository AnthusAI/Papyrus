"use client";

import "./story-localizations.css";
import { useCallback, useEffect, useState } from "react";
import { createPortal } from "react-dom";
import Link from "next/link";
import { Check, CircleDot, Languages } from "lucide-react";
import type { NativeBoardIssue } from "../lib/newsroom-board";
import { getNewsroomNavHref } from "../lib/newsroom-nav";
import { isPublishedLocalization, localizationBadgeText, type StoryLocalization } from "../lib/story-localizations";
import type { StoryLanguageRow } from "../lib/content-actions-client";
import { translateChoiceText } from "../lib/story-localizations";
import { loadStoryLanguages, requestStoryTranslation } from "./story-localize-client";
import type { StoryLocalizationsController } from "./use-story-localizations";

export const LOCALIZATIONS_SLOT_ATTRIBUTE = "data-story-card-localizations";
export const LOCALIZATIONS_SLOT_CLASS = "story-card-localizations-slot";

/** One language's badge on a card: the tag, a check or a dot, and its state in words (`es ✓ published`, `zh • draft`). The icon repeats what the words say. */
function LocalizationBadge({ localization }: { localization: StoryLocalization }) {
  const published = isPublishedLocalization(localization);
  const Icon = published ? Check : CircleDot;
  return <span className="story-localization-badge" data-localization-state={published ? "published" : localization.status || "draft"} title={localizationBadgeText(localization)}>
    <span className="story-localization-language">{localization.language}</span><Icon aria-hidden size={11} /><span>{published ? "published" : localization.status || "draft"}</span>
  </span>;
}

/** The line of language badges on each Story card that has localizations. The card is the original; its translations are not cards of their own. */
export function StoryCardLocalizations({ issues, slots, localizations }: { issues: readonly NativeBoardIssue[]; slots: Map<string, HTMLElement>; localizations: StoryLocalizationsController }) {
  return <>{issues.map(issue => {
    const slot = issue.kind === "contentItem" && issue.languageGroupKey ? slots.get(issue.id) : undefined;
    const found = issue.languageGroupKey ? localizations.byGroup.get(issue.languageGroupKey) : undefined;
    if (!slot || !found?.length) return null;
    return createPortal(<span className="story-localization-badges" data-story-localizations={issue.nativeId}>
      {found.map(localization => <LocalizationBadge key={localization.lineageId} localization={localization} />)}
    </span>, slot, issue.id);
  })}</>;
}

function changedText(at: string | null | undefined): string {
  if (!at) return "";
  const moment = new Date(at);
  return Number.isNaN(moment.getTime()) ? at : new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(moment);
}

/**
 * The Translate action: pick one of the site's enabled languages and ask for the translation. It is the Stories operation `localize` (`papyrus stories localizations create`,
 * and the MCP tool), run by the content-actions function as the signed-in person, so the console, the CLI and MCP share the one operation and its checks: only a published
 * Story, only a language the site translates into, and a site that has its translation automation. A refusal is shown as the operation words it. The request is written and
 * the site's runner saves an unpublished translation, which this never publishes.
 */
export function StoryTranslateControl({ lineageId, onRequested }: { lineageId: string; onRequested?: () => void }) {
  const [state, setState] = useState<{ published: boolean; languages: StoryLanguageRow[] } | null>(null);
  const [language, setLanguage] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ tone: "ok" | "problem"; text: string } | null>(null);
  const load = useCallback(() => loadStoryLanguages(lineageId).then(
    result => { setState({ published: result.published, languages: result.languages }); setLanguage(current => current || result.languages.find(row => !row.upToDate)?.language || result.languages[0]?.language || ""); },
    reason => setMessage({ tone: "problem", text: reason instanceof Error ? reason.message : "Could not read the site's languages." }),
  ), [lineageId]);
  useEffect(() => { setState(null); setMessage(null); setLanguage(""); void load(); }, [load]);
  const ask = async () => {
    setBusy(true); setMessage(null);
    try {
      const answer = await requestStoryTranslation(lineageId, language);
      setMessage({ tone: "ok", text: `Asked for the ${answer.language} translation. The site's runner translates it and saves it unpublished; it shows here when it is saved.` });
      await load(); onRequested?.();
    } catch (reason) {
      setMessage({ tone: "problem", text: reason instanceof Error ? reason.message : "The translation could not be requested." });
    } finally { setBusy(false); }
  };
  if (!state) return <p className="story-localizations-note" data-translate-loading>{message ? message.text : "Reading the site's languages…"}</p>;
  if (!state.languages.length) return <p className="story-localizations-note" data-translate-none>This site translates into no other language.</p>;
  return <div className="story-translate" data-story-translate>
    <label className="story-translate-label">Translate into
      <select value={language} onChange={event => setLanguage(event.target.value)} disabled={busy || !state.published} data-translate-language>
        {state.languages.map(row => <option key={row.language} value={row.language}>{translateChoiceText(row)}</option>)}
      </select>
    </label>
    <button type="button" className="story-translate-button" onClick={() => void ask()} disabled={busy || !state.published || !language} data-translate-button>
      <Languages aria-hidden size={13} />{busy ? "Asking…" : "Translate"}
    </button>
    {!state.published ? <p className="story-localizations-note" data-translate-unpublished>Only a published Story can be translated.</p> : null}
    {message ? <p className="story-localizations-note" role={message.tone === "problem" ? "alert" : "status"} data-translate-message={message.tone}>{message.text}</p> : null}
  </div>;
}

/**
 * The Localizations section of a Story's detail view: the original and each translation with its stage, status, last change and a link that opens it for editing, and the
 * Translate action for a language that has none or an old one.
 */
export function StoryLocalizationsPanel({ issue, localizations, stageLabel }: { issue: NativeBoardIssue; localizations: StoryLocalizationsController; stageLabel: (stage: string) => string }) {
  const found = issue.languageGroupKey ? localizations.byGroup.get(issue.languageGroupKey) : undefined;
  const loaded = found !== undefined;
  return <section className="story-localizations" aria-label="Localizations" data-story-localizations-panel={issue.nativeId}>
    <h3 className="story-localizations-heading"><Languages aria-hidden size={15} />Localizations</h3>
    {!loaded ? <p className="story-localizations-note">Reading the translations…</p> : <ul className="story-localizations-list">
      <li className="story-localizations-item" data-localization-language={issue.language ?? ""} data-localization-original="true">
        <span className="story-localization-language">{issue.language ?? "original"}</span>
        <span className="story-localizations-state">Original · {stageLabel(issue.nativeStatus)}</span>
        <span className="story-localizations-changed">{changedText(issue.updated_at)}</span>
      </li>
      {found.map(localization => <li key={localization.lineageId} className="story-localizations-item" data-localization-language={localization.language}>
        <span className="story-localization-language">{localization.language}</span>
        <span className="story-localizations-state">{localization.stage && stageLabel(localization.stage).toLowerCase() !== localization.status.toLowerCase() ? `${stageLabel(localization.stage)} · ` : ""}{localization.status}{localization.syncState && localization.syncState !== "current" ? ` · ${localization.syncState}` : ""}</span>
        <span className="story-localizations-changed">{changedText(localization.updatedAt)}</span>
        <Link className="story-localizations-open" href={getNewsroomNavHref(localization.href)}>Open</Link>
      </li>)}
    </ul>}
    {loaded && !found.length ? <p className="story-localizations-note">This Story has no translations yet.</p> : null}
    <StoryTranslateControl lineageId={issue.nativeId} onRequested={() => { void localizations.refresh(); }} />
  </section>;
}
