"use client";

import { Brain, Megaphone, Settings, TriangleAlert } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { callAnnouncements, type AnnouncementsApi } from "../lib/announcements-client";
import { announcementsDoor } from "../lib/announcements-door-client";
import { createDemoAnnouncementsDoor } from "../lib/announcements-demo";
import { createFixtureApi } from "../lib/announcements-fixture";
import { failureText, type AnnouncementSettings } from "../lib/announcements-model";
import { isLocalPreviewEnabled } from "../lib/local-preview";
import { newsroomHref } from "../lib/newsroom-base-path";
import { getNewsroomNavHref } from "../lib/newsroom-nav";
import { SITE_BRAND } from "../lib/site-brand";
import { AnnouncementsList } from "./announcement-lines";
import { AnnouncementsPauseCard } from "./announcements-pause";
import { articlesAccessBlocked } from "./newsroom-articles-view";
import { NewsDeskAccessGate } from "./newsroom-access-gate";
import { useOptionalNewsDeskClient } from "./news-desk-client-provider";
import { NewsroomOpsShell } from "./newsroom-ops-shell";

/**
 * The Announcements page: every announcement the site made, newest first, one row for each Delivery (its channel, its Story, where it stands, when it goes or went and how it is
 * reviewed), with what is overdue first. Each row opens the Delivery's own page. The pause switch sits above the list. The list is the read behind `papyrus announcements history list`
 * (indexed, a page at a time); the page reads on open and when asked and never subscribes to anything. Editors read; an admin pauses and resumes.
 */
export function NewsroomAnnouncementsPage({ demo }: { demo: boolean }) {
  const session = useOptionalNewsDeskClient();
  const previewMode = demo || isLocalPreviewEnabled();
  const blocked = !previewMode && articlesAccessBlocked(session?.shell.phase);
  const isAdmin = previewMode || session?.shell.dashboard?.canManageUsers === true;
  const api: AnnouncementsApi = useMemo(() => (previewMode ? createFixtureApi() : callAnnouncements), [previewMode]);
  const door = useMemo(() => (previewMode ? createDemoAnnouncementsDoor() : announcementsDoor), [previewMode]);
  const [settings, setSettings] = useState<AnnouncementSettings | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const live = useRef(true);
  useEffect(() => {
    live.current = true;
    return () => { live.current = false; };
  }, []);

  const load = useCallback(async () => {
    const answer = await api<{ settings: AnnouncementSettings }>("announcementsSettings");
    if (!live.current) return;
    if (answer.ok === false) { setProblem(failureText(answer)); return; }
    setProblem(null);
    setSettings(answer.settings);
  }, [api]);
  useEffect(() => { if (!blocked) void load(); }, [blocked, load]);

  if (blocked) return <NewsDeskAccessGate shell={session?.shell ?? null} />;
  return (
    <NewsroomOpsShell activeTab="announcements" appTitle={SITE_BRAND.appTitle} backHref="/" backLabel={SITE_BRAND.backToHomeLabel} demo={demo} pageTitle="Announcements">
      <div className="announcements" data-announcements-page>
        <header className="announcements__heading">
          <h2><Megaphone aria-hidden="true" size={24} /> Announcements</h2>
          <p>Every announcement, newest first: where each Story was announced, when it goes or went, and who has to release it.</p>
        </header>
        {problem ? <p className="announcements__notice" data-kind="problem" role="alert" data-announcements-page-problem><TriangleAlert aria-hidden="true" size={18} /> {problem}</p> : null}
        {settings ? <AnnouncementsPauseCard api={api} pause={settings.pause} canChange={isAdmin} onChanged={load} /> : null}
        {settings && !isAdmin ? <p className="announcements__quiet" data-announcements-readonly>Only an admin can pause or resume announcements.</p> : null}
        {/* The settings (rules, budget and prices, the native cover, the X account) have their own page and their own reads: they are reachable here whatever the list below does. */}
        <p className="announcements__quiet" data-announcements-settings-link>
          <a href={getNewsroomNavHref(newsroomHref("administration", "announcements"), demo)}><Settings aria-hidden="true" size={14} /> Announcement settings: rules, review, budget and prices, the X account</a>
        </p>
        <p className="announcements__quiet" data-announcements-learned-link>
          <a href={getNewsroomNavHref(newsroomHref("announcements", "learned"), demo)}><Brain aria-hidden="true" size={14} /> What the drafter learned from edits, and the switch for each rule</a>
        </p>
        <section className="announcements__card" data-announcements-section="list" aria-labelledby="ann-list">
          <header><h3 id="ann-list">Announcements</h3><span>One row for each channel.</span></header>
          <AnnouncementsList door={door} editHref={(line) => getNewsroomNavHref(newsroomHref("announcements", encodeURIComponent(line.id)), demo)} />
        </section>
      </div>
    </NewsroomOpsShell>
  );
}
