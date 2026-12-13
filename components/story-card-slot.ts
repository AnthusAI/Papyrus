"use client";

import { useEffect, useState, type RefObject } from "react";

const STORY_CARD_SELECTOR = '.issue-card[data-issue-id^="contentItem:"]';

/**
 * One empty container on each Story card, on its own line under the owner row, found again whenever the board changes (the way the schedule and checklist lines are
 * made: the Kanbus card has no slot for them). The container takes no clicks, so a tap lands on the card. Nothing here touches what Kanbus renders.
 */
export function useStoryCardSlots(root: RefObject<HTMLElement | null>, enabled: boolean, attribute: string, className: string): Map<string, HTMLElement> {
  const [slots, setSlots] = useState<Map<string, HTMLElement>>(new Map());
  useEffect(() => {
    const board = root.current;
    if (!enabled || !board) { setSlots(previous => (previous.size ? new Map() : previous)); return; }
    const scan = () => {
      const found = new Map<string, HTMLElement>();
      for (const card of board.querySelectorAll<HTMLElement>(STORY_CARD_SELECTOR)) {
        const id = card.getAttribute("data-issue-id");
        const row = card.querySelector<HTMLElement>(".issue-card-owner");
        if (!id || !row) continue;
        let slot = row.parentElement?.querySelector<HTMLElement>(`:scope > [${attribute}]`) ?? null;
        if (!slot) {
          slot = document.createElement("div");
          slot.setAttribute(attribute, "");
          slot.className = className;
          row.insertAdjacentElement("afterend", slot);
        }
        found.set(id, slot);
      }
      setSlots(previous => (previous.size === found.size && [...found].every(([id, slot]) => previous.get(id) === slot) ? previous : found));
    };
    scan();
    const observer = new MutationObserver(scan);
    observer.observe(board, { childList: true, subtree: true });
    return () => observer.disconnect();
  }, [root, enabled, attribute, className]);
  return slots;
}
