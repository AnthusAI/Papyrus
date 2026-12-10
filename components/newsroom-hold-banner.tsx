"use client";

import { PauseCircleIcon } from "lucide-react";
import { useEffect, useState } from "react";
import { isLocalPreviewEnabled } from "../lib/local-preview";
import { newsroomHoldBannerText, type NewsroomHoldState } from "../lib/newsroom-hold";
import { fetchNewsroomHold } from "../lib/newsroom-hold-client";

/** Says so when the newsroom is on hold for a move, and since when. Asked once when the page loads; there is no polling. */
export function NewsroomHoldBanner() {
  const [hold, setHold] = useState<NewsroomHoldState | null>(null);

  useEffect(() => {
    if (isLocalPreviewEnabled()) return;
    let cancelled = false;
    fetchNewsroomHold()
      .then((answer) => {
        if (!cancelled) setHold(answer);
      })
      .catch((error: unknown) => {
        console.warn("The newsroom hold could not be read, so no hold banner is shown.", error);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  if (!hold?.held) return null;
  return (
    <div
      data-newsroom-hold-banner
      role="status"
      className="sticky top-0 z-50 flex items-center justify-center gap-2 bg-amber-300 px-3 py-2 text-center text-sm font-semibold text-black"
    >
      <PauseCircleIcon aria-hidden="true" className="size-4 shrink-0" />
      <span>{newsroomHoldBannerText(hold.since)} Reading works; saving is refused until the hold is lifted.</span>
    </div>
  );
}
