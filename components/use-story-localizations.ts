"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type { StoryLocalization } from "../lib/story-localizations";
import { loadStoryLocalizations } from "./story-localizations-client";

export type StoryLocalizationsController = {
  /** The localizations of each language group read so far (an empty list for a Story with none). */
  byGroup: ReadonlyMap<string, readonly StoryLocalization[]>;
  /** Read every shown group again, in batches: the board's timer calls this. */
  refresh: () => Promise<void>;
};

/**
 * The localizations of the Stories on the board, for the badges and the detail view: one batched read (25 groups to a request) of the groups not read yet whenever the shown
 * cards change, and of all shown groups again on a refresh. Nothing is read for a card at a time.
 */
export function useStoryLocalizations(groups: readonly string[], enabled: boolean): StoryLocalizationsController {
  const [byGroup, setByGroup] = useState<ReadonlyMap<string, readonly StoryLocalization[]>>(new Map());
  const knownRef = useRef(byGroup);
  const groupsRef = useRef(groups);
  groupsRef.current = groups;
  const signature = groups.join("\n");
  const read = useCallback(async (wanted: readonly string[]) => {
    if (!wanted.length) return;
    try {
      const found = await loadStoryLocalizations(wanted);
      const next = new Map(knownRef.current);
      for (const [group, localizations] of found) next.set(group, localizations);
      knownRef.current = next;
      setByGroup(next);
    } catch {
      // The badges are extra: a failed read leaves the cards as they are, and the next refresh tries again.
    }
  }, []);
  useEffect(() => {
    if (!enabled) return;
    void read(groupsRef.current.filter(group => !knownRef.current.has(group)));
  }, [enabled, read, signature]);
  const refresh = useCallback(async () => { if (enabled) await read(groupsRef.current); }, [enabled, read]);
  return { byGroup, refresh };
}
