"use client";

import { useMemo } from "react";
import { createIssueDoor } from "../lib/issue-story-door-client";
import { createDemoIssueDoor } from "../lib/issue-story-demo";
import { SITE_BRAND } from "../lib/site-brand";
import { useOptionalNewsDeskClient } from "./news-desk-client-provider";
import { IssueStoryPanel } from "./issue-story-panel";
import { NewsroomOpsShell } from "./newsroom-ops-shell";

/**
 * The weekly issue page: the panel beside the body of an issue that is a Story. `?issue=<the issue Story's id>` reads the site's issue through the announcements doors (the operation table's
 * `announcements_issue_*` rows); `?demo=1` is the demo issue in memory for previews. Admins approve; editors steer.
 */
export function NewsroomIssuePage({ demo, issue }: { demo: boolean; issue: string | null }) {
  const session = useOptionalNewsDeskClient();
  const demoIssue = useMemo(() => (demo ? createDemoIssueDoor() : null), [demo]);
  const door = useMemo(() => (demoIssue ? demoIssue.door : issue ? createIssueDoor(issue) : null), [demoIssue, issue]);
  const isAdmin = demo || session?.shell.dashboard?.canManageUsers === true;
  return (
    <NewsroomOpsShell activeTab="announcements" appTitle={SITE_BRAND.appTitle} backHref="/" backLabel={SITE_BRAND.backToHomeLabel} demo={demo} pageTitle="Weekly issue">
      {door ? (
        <IssueStoryPanel door={door} isAdmin={isAdmin} demoControls={demoIssue ? { arrive: demoIssue.arrive, rateDown: demoIssue.rateDown } : undefined} />
      ) : <p className="issue__why" data-issue-not-served>Name the issue to show: <code>?issue=</code> and the issue Story&apos;s id, or <code>?demo=1</code> for the demo.</p>}
    </NewsroomOpsShell>
  );
}
