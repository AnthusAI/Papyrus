"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type { AnnouncementsApi } from "../lib/announcements-client";
import { failureText, formatWhen } from "../lib/announcements-model";

const outcomes = {
  running: "In progress",
  interrupted: "Interrupted",
  completed: "Completed",
  empty: "No public posts",
  failed: "Failed",
  refused: "Not run",
} as const;

type Run = {
  runId: string;
  query: string;
  status: keyof typeof outcomes;
  startedAt: string;
  reservedUsd?: string;
  summary: { publicPosts?: number; estimatedUsd?: string; errorCode?: string; providerRequestMade?: boolean };
};

export function OpportunitiesRunHistory({ api, revision, searchEnabled }: {
  api: AnnouncementsApi; revision: number; searchEnabled: boolean;
}) {
  const [opened, setOpened] = useState(searchEnabled);
  if (!opened && !searchEnabled) return <button type="button" className="announcements__button" onClick={() => setOpened(true)}>Open search history</button>;
  return <RunHistory api={api} revision={revision} />;
}

function RunHistory({ api, revision }: { api: AnnouncementsApi; revision: number }) {
  const [runs, setRuns] = useState<Run[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [pending, setPending] = useState(true);
  const [problem, setProblem] = useState<string | null>(null);
  const request = useRef(0);
  const read = useCallback(async (cursor?: string) => {
    const id = ++request.current;
    setPending(true);
    setProblem(null);
    if (!cursor) { setRuns([]); setNextCursor(null); }
    try {
      const result = await api<{ runs: Run[]; nextCursor: string | null }>("opportunitiesRunHistory", cursor ? { cursor } : {});
      if (id !== request.current) return;
      if (!result.ok) { setProblem(failureText(result)); return; }
      setRuns((previous) => cursor ? [...previous, ...result.runs] : result.runs);
      setNextCursor(result.nextCursor);
    } catch {
      if (id === request.current) setProblem("Saved search history is unavailable.");
    } finally {
      if (id === request.current) setPending(false);
    }
  }, [api]);

  useEffect(() => {
    void read();
    return () => { request.current += 1; };
  }, [read, revision]);

  return <section aria-label="Search history" aria-busy={pending}>
    <h3>Search history</h3>
    <p className="announcements__quiet">The last 30 days. No copies of posts are saved here.</p>
    {pending ? <p role="status">Loading history…</p> : null}
    {problem ? <p role="alert">{problem}</p> : null}
    {!pending && !problem && !runs.length && !nextCursor ? <p>No saved searches yet.</p> : null}
    {runs.length ? <ul>{runs.map((run) => <li key={run.runId}>
      <strong>{run.query}</strong> · {outcomes[run.status] ?? run.status} · {formatWhen(run.startedAt)}
      {run.summary.publicPosts !== undefined ? <> · {run.summary.publicPosts} public posts</> : null}
      {run.reservedUsd !== undefined ? <> · Reserved USD {run.reservedUsd}</> : null}
      {run.summary.estimatedUsd !== undefined ? <> · Estimated USD {run.summary.estimatedUsd}</> : null}
      {run.summary.providerRequestMade === false ? <> · No request made to X</> : null}
      {run.status === "interrupted" ? <> · Outcome not recorded. Check allowance before trying again.</> : null}
      <details><summary>Run details</summary><code>{run.runId}</code>{run.summary.errorCode ? <p>{run.summary.errorCode}</p> : null}</details>
    </li>)}</ul> : null}
    {nextCursor ? <button type="button" className="announcements__button" disabled={pending} onClick={() => void read(nextCursor)}>Older searches</button> : null}
    <button type="button" className="announcements__button" disabled={pending} onClick={() => void read()}>Refresh history</button>
  </section>;
}
