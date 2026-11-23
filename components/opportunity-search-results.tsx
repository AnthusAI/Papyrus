"use client";

import React from "react";

export type OpportunityCapture = {
  capture: Record<string, { data: { id: string; text: string }[] }>;
  receipt: { publicPosts: number; postsReturnedByX: number; usersReturnedByX: number; reservedUsd: string; estimatedUsd: string; reservedThisCycleUsd: string };
};

export function OpportunitySearchResults({ searching, searchProblem, capture, downloadOpportunityCapture }: {
  searching: boolean;
  searchProblem: string | null;
  capture: OpportunityCapture | null;
  downloadOpportunityCapture: () => void;
}) {
  return <>
    <div aria-live="polite">
      {searching ? <p role="status">Searching X…</p> : null}
      {searchProblem ? <p role="alert" className="announcements__notice">{searchProblem}{capture ? " Previous search results are still shown below." : ""}</p> : null}
      {capture ? <p role="status">{capture.receipt.publicPosts ? "Results from the last completed search." : "No public posts matched the last search. Try a different query if enough budget remains."}</p> : null}
    </div>
    {capture?.receipt.publicPosts ? <ul>
      {Object.values(capture.capture).flatMap((page) => page.data).filter((post) => /^[0-9]{1,20}$/.test(post.id)).map((post) =>
        <li key={post.id}><p style={{ overflowWrap: "anywhere" }}>{post.text}</p><a href={`https://x.com/i/web/status/${post.id}`} target="_blank" rel="noopener noreferrer">Open on X</a></li>
      )}
    </ul> : null}
    {capture ? <div className="announcements__actions">
      <span>{capture.receipt.publicPosts} public posts. Estimated cost ${capture.receipt.estimatedUsd}; reserved ${capture.receipt.reservedUsd} for this search (${capture.receipt.reservedThisCycleUsd} this cycle). This is not an X bill.</span>
      <button type="button" className="announcements__button" onClick={downloadOpportunityCapture}>Download search results</button>
    </div> : null}
  </>;
}
