"use client";

import { Brain } from "lucide-react";
import { useMemo } from "react";
import { announcementsDoor } from "../lib/announcements-door-client";
import { learnedRulesWriteDoor } from "../lib/announcements-write-door-client";
import { learnedRulesApi, type LearnedRulesApi } from "../lib/learned-rules";
import { createDemoLearnedRulesApi } from "../lib/learned-rules-demo";
import { isLocalPreviewEnabled } from "../lib/local-preview";
import { newsroomHref } from "../lib/newsroom-base-path";
import { getNewsroomNavHref } from "../lib/newsroom-nav";
import { SITE_BRAND } from "../lib/site-brand";
import { LearnedRulesPanel } from "./learned-rules-panel";
import { articlesAccessBlocked } from "./newsroom-articles-view";
import { NewsDeskAccessGate } from "./newsroom-access-gate";
import { useOptionalNewsDeskClient } from "./news-desk-client-provider";
import { NewsroomOpsShell } from "./newsroom-ops-shell";

/**
 * What the drafter learned (PPY-e705a8): the rules and examples the announcement drafter reads because people edited its posts, each with who, when, where it came from and how its drafts ended,
 * and the switch for each. Reading and switching are an admin's; the page asks the announcements doors, which check the role again. The reads and changes are the ones behind
 * `papyrus announcements learned list | accept | reject | retire` and `examples stop`.
 */
export function NewsroomLearnedRulesPage({ demo }: { demo: boolean }) {
  const session = useOptionalNewsDeskClient();
  const previewMode = demo || isLocalPreviewEnabled();
  const blocked = !previewMode && articlesAccessBlocked(session?.shell.phase);
  const isAdmin = previewMode || session?.shell.dashboard?.canManageUsers === true;
  const api: LearnedRulesApi = useMemo(() => (previewMode ? createDemoLearnedRulesApi() : learnedRulesApi(announcementsDoor, learnedRulesWriteDoor)), [previewMode]);
  if (blocked) return <NewsDeskAccessGate shell={session?.shell ?? null} />;
  return (
    <NewsroomOpsShell activeTab="announcements" appTitle={SITE_BRAND.appTitle} backHref="/" backLabel={SITE_BRAND.backToHomeLabel} demo={demo} pageTitle="What the drafter learned">
      <div className="announcements" data-learned-rules-page>
        <header className="announcements__heading">
          <h2><Brain aria-hidden="true" size={24} /> What the drafter learned</h2>
          <p>When a person rewrites a post, the drafter can learn from it. Here is everything it learned, who taught it and when, how its drafts ended, and the switch for each.</p>
          <p><a href={getNewsroomNavHref(newsroomHref("announcements"), demo)}>Back to the announcements</a></p>
        </header>
        {isAdmin ? <LearnedRulesPanel api={api} canChange /> : <p className="learned-rules__plain" data-learned-readonly>Only an admin sees what the drafter learned and switches it on or off.</p>}
      </div>
    </NewsroomOpsShell>
  );
}
