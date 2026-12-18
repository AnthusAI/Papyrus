"use client";

import { useEffect, useState } from "react";
import { NewsroomArticleEditor } from "./newsroom-article-editor";
import { NewsroomOpsShell, NewsroomOpsStatusBanner } from "./newsroom-ops-shell";
import { NewsDeskAccessGate } from "./newsroom-access-gate";
import { articlesAccessBlocked } from "./newsroom-articles-view";
import { useOptionalNewsDeskClient } from "./news-desk-client-provider";
import { StoryChecklistPanel } from "./story-checklist-panel";
import { resolveStoryAddress, StoryAddressNotFound, type ResolvedStoryAddress } from "./story-address-client";
import { isLocalPreviewEnabled } from "../lib/local-preview";
import { SITE_BRAND } from "../lib/site-brand";
import { storyAddressPath, type StoryAddress } from "../lib/story-newsroom-address";

/**
 * A Story's own newsroom page, `/newsroom/stories/<public id>[<language>/][versions/<n>/]` (Ryan, 2026-12-11). The id selects the Story through its claim;
 * without a version the page opens the newest one, so a shared link always shows the current text. A version page shows that version and says when a
 * newer one exists, with a link to the current-version address. The Story's checklist is under the editor.
 */
export function NewsroomStoryPage({ address, claimId, tenantId, reviewOrigin }: { address: StoryAddress; claimId: string; tenantId: string | null; reviewOrigin?: string }) {
  const session = useOptionalNewsDeskClient();
  const preview = isLocalPreviewEnabled();
  const blocked = !preview && articlesAccessBlocked(session?.shell.phase);
  const [resolved, setResolved] = useState<ResolvedStoryAddress | null>(null);
  const [problem, setProblem] = useState<{ notFound: boolean; message: string } | null>(null);
  useEffect(() => {
    if (blocked) return;
    let cancelled = false;
    setResolved(null);
    setProblem(null);
    resolveStoryAddress(address, claimId, tenantId).then(
      (found) => { if (!cancelled) setResolved(found); },
      (error: unknown) => {
        if (cancelled) return;
        setProblem({ notFound: error instanceof StoryAddressNotFound, message: error instanceof Error ? error.message : "The Story could not be opened." });
      },
    );
    return () => { cancelled = true; };
  }, [address, blocked, claimId, tenantId]);

  if (blocked) return <NewsDeskAccessGate shell={session?.shell ?? null} />;
  if (!resolved) {
    return (
      <NewsroomOpsShell activeTab="articles" appTitle={SITE_BRAND.appTitle} backHref="/" backLabel={SITE_BRAND.backToHomeLabel} pageTitle="Story">
        {problem
          ? <div data-newsroom-story-address-problem={problem.notFound ? "not-found" : "error"}><NewsroomOpsStatusBanner tone="error">{problem.message}</NewsroomOpsStatusBanner></div>
          : <p aria-busy="true" data-newsroom-story-address-loading role="status">Opening the Story…</p>}
      </NewsroomOpsShell>
    );
  }
  const versionPage = address.version !== null;
  return (
    <NewsroomArticleEditor
      key={resolved.versionId}
      articleId={resolved.versionId}
      demo={false}
      currentVersionHref={versionPage ? storyAddressPath(address) : undefined}
      revisionPreviewBase={reviewOrigin && !address.language && /^https:\/\/[^/]+$/.test(reviewOrigin) ? `${reviewOrigin}/api/story-preview-link/${address.publicId}` : undefined}
      after={<StoryChecklistPanel lineageId={resolved.lineageId} storyIssueId={`contentItem:${resolved.lineageId}`} />}
    />
  );
}
