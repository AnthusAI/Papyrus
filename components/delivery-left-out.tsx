"use client";
import "./issue-story-panel.css";

import { useEffect, useState } from "react";
import { ListX, TriangleAlert } from "lucide-react";
import type { DoorAnswer, IssueDoor, IssueView } from "../lib/issue-story";
import { LeftOutList } from "./issue-story-panel";

/**
 * What a newsletter issue left out, beside the words of its Delivery (PPY-849bf1): each Story the inserter or a person kept out, with why, and Restore for one a person removed. It reads
 * the issue when the page opens and when its version changes. An email that is not an issue (an alert) has no such list, and the panel is not drawn.
 */
export function DeliveryLeftOut({ deliveryId, version, door, dirty, onRestored }: { deliveryId: string; version: number; door: Pick<IssueDoor, "read" | "restore">; dirty: boolean; onRestored: () => void }) {
  const [view, setView] = useState<IssueView | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    door.read().then(
      (answer) => {
        if (!live) return;
        setView(answer.ok ? answer.view : null);
        setProblem(answer.ok || answer.code === "not_found" ? null : answer.message);
      },
      (error) => { if (live) setProblem(error instanceof Error ? error.message : "It did not answer."); },
    );
    return () => { live = false; };
  }, [door, deliveryId, version]);
  const take = (answer: DoorAnswer) => {
    if (!answer.ok) { setProblem(answer.message); return; }
    setProblem(null);
    setView(answer.view);
    onRestored();
  };
  if (!view && !problem) return null;
  return (
    <section className="dde-panel" aria-labelledby="delivery-left-out" data-delivery-left-out>
      <h2 className="dde-panel__title" id="delivery-left-out"><ListX aria-hidden="true" size={16} /> Left out{view ? ` (${view.leftOut.length})` : ""}</h2>
      {problem ? <p className="dde-problem" role="alert" data-left-out-problem><TriangleAlert aria-hidden="true" size={14} /> {problem}</p> : null}
      {view ? (
        <>
          <p className="dde-quiet">{dirty ? "Save or discard your changes to restore a Story." : "Stories this issue does not hold, and why. Restore brings back one a person removed, with the words it had."}</p>
          <LeftOutList items={view.leftOut} door={door} take={take} canChange={!dirty && view.status !== "sent" && view.inserter !== "paused"} />
        </>
      ) : null}
    </section>
  );
}
