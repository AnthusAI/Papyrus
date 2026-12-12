"use client";

import "./story-localizations.css";
import { createPortal } from "react-dom";
import Link from "next/link";
import { Check, CircleDot, Languages } from "lucide-react";
import type { NativeBoardIssue } from "../lib/newsroom-board";
import { getNewsroomNavHref } from "../lib/newsroom-nav";
import { isPublishedLocalization, localizationBadgeText, type StoryLocalization } from "../lib/story-localizations";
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
 * The Localizations section of a Story's detail view: the original and each translation with its stage, status, last change and a link that opens it. Starting a translation
 * is not a console action yet (a translation is started by the CLI or MCP `stories localizations create`, or by the site's translate-on-publish setting), so the section
 * shows that state read-only and says so.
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
    <p className="story-localizations-note" data-localizations-read-only>
      Starting a translation is not a console action yet. Run <code>papyrus stories localizations create {issue.nativeId} --language TAG</code>, or ask an agent to.
    </p>
  </section>;
}
