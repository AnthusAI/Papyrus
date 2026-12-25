"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type { ContentItemVersionRecord } from "../lib/content-item-lifecycle";
import { loadNewsroomStoryByLineage } from "./news-desk-taxonomy-client";

export type LinkedStory = {
  version: ContentItemVersionRecord | null;
  /** Why the link opens nothing, in words for the editor; null while it is read and when the Story was found. */
  problem: string | null;
  /** Read the Story again, after a change in its panel or on the board's timer. */
  refresh: () => Promise<void>;
};

/**
 * The Story a board link names when none of the loaded columns holds it (PPY-d39e57). A column loads its newest Stories and a closed column none, so a link to an older or a
 * published Story used to open the bare board. `lineageId` is null when the board already shows the Story, and then nothing is read.
 */
export function useLinkedStory(lineageId: string | null): LinkedStory {
  const [answer, setAnswer] = useState<{ lineageId: string; version: ContentItemVersionRecord | null; problem: string | null } | null>(null);
  const wantedRef = useRef(lineageId);
  wantedRef.current = lineageId;
  const read = useCallback(async () => {
    const wanted = wantedRef.current;
    if (!wanted) return;
    try {
      const version = await loadNewsroomStoryByLineage(wanted);
      if (wantedRef.current === wanted) setAnswer({ lineageId: wanted, version, problem: version ? null : "The Story this link names is not on the board. It may have been deleted, or the link may be incomplete." });
    } catch (reason: unknown) {
      if (wantedRef.current !== wanted) return;
      const problem = `The Story this link names could not be opened: ${reason instanceof Error ? reason.message : "the newsroom did not answer."}`;
      setAnswer(current => current?.lineageId === wanted && current.version ? current : { lineageId: wanted, version: null, problem });   // a failed refresh keeps what is shown
    }
  }, []);
  useEffect(() => { void read(); }, [lineageId, read]);
  const current = answer && answer.lineageId === lineageId ? answer : null;
  return { version: current?.version ?? null, problem: current?.problem ?? null, refresh: read };
}
