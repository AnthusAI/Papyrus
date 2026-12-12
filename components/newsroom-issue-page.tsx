"use client";

import { useMemo } from "react";
import { createDemoIssueDoor } from "../lib/issue-story-demo";
import { SITE_BRAND } from "../lib/site-brand";
import { IssueStoryPanel } from "./issue-story-panel";
import { NewsroomOpsShell } from "./newsroom-ops-shell";

/**
 * The weekly issue page. Only the demo is served until the console's door reads the issue from the site (the `issueStory` read of `announcements/issue_story.py`); a page that is not the
 * demo says so, in words, rather than showing anything made up.
 */
export function NewsroomIssuePage({ demo }: { demo: boolean }) {
  const demoIssue = useMemo(() => (demo ? createDemoIssueDoor() : null), [demo]);
  return (
    <NewsroomOpsShell activeTab="announcements" appTitle={SITE_BRAND.appTitle} backHref="/" backLabel={SITE_BRAND.backToHomeLabel} demo={demo} pageTitle="Weekly issue">
      {demoIssue ? (
        <IssueStoryPanel door={demoIssue.door} isAdmin demoControls={{ arrive: demoIssue.arrive, rateDown: demoIssue.rateDown }} />
      ) : <p className="issue__why" data-issue-not-served>The issue panel is shown with <code>?demo=1</code> until the console reads issues from the site.</p>}
    </NewsroomOpsShell>
  );
}
