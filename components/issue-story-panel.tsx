"use client";
import "./issue-story-panel.css";

import { useCallback, useEffect, useState } from "react";
import { Bot, CircleCheck, Hourglass, PencilLine, Undo2, TriangleAlert, UserPen, X } from "lucide-react";
import { KIND_WORDS, type DoorAnswer, type IssueDoor, type IssueEntry, type IssueView, type LeftOut } from "../lib/issue-story";

/**
 * The panel beside the Story body of a weekly issue (PPY-2c29e5, PPY-4108ef, PPY-849bf1): what the issue holds and who owns each entry, what was left out and why, and the actions an
 * editor steers with: remove an entry (with a one-line reason), restore one a person removed, rewrite an entry's words (which pins it), and, for an admin, approve the issue. The
 * body itself is edited in the Story editor; this panel never shows words the Story does not hold. Every state is a mark and words together.
 */
export function IssueStoryPanel({ door, isAdmin, demoControls }: { door: IssueDoor; isAdmin: boolean; demoControls?: { arrive: () => IssueView; rateDown: () => IssueView } }) {
  const [view, setView] = useState<IssueView | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const take = useCallback((answer: DoorAnswer) => {
    if (answer.ok) { setView(answer.view); setProblem(null); } else setProblem(answer.message);
  }, []);
  useEffect(() => { void door.read().then(take); }, [door, take]);
  if (!view) return <p className="issue__why">Loading the issue.</p>;
  const approved = view.status === "approved";
  return (
    <div className="issue" data-issue-panel data-issue-status={view.status}>
      <header className="issue__head">
        <h2><PencilLine aria-hidden="true" size={22} /> {view.title}</h2>
        <p className="issue__facts">
          <span className="issue__status" data-issue-status-words>
            {approved ? <CircleCheck aria-hidden="true" size={15} /> : <Hourglass aria-hidden="true" size={15} />}
            {approved ? `Approved by ${view.approvedBy}${view.sendsAt ? `, goes ${view.sendsAt}` : ""}` : "Draft: open for steering"}
          </span>
          <span>Version {view.version}</span>
          <span>{approved ? "The inserter waits until the issue returns to draft." : "The inserter adds Stories as they reach the floor."}</span>
        </p>
      </header>
      {view.note ? <p className="issue__note" role="status" data-issue-note><TriangleAlert aria-hidden="true" size={16} /> {view.note}</p> : null}
      {problem ? <p className="issue__problem" role="alert" data-issue-problem><TriangleAlert aria-hidden="true" size={16} /> {problem}</p> : null}
      <section className="issue__card" aria-labelledby="issue-in" data-issue-section="included">
        <header><h3 id="issue-in">In this issue ({view.entries.length})</h3><span>In the shared quality order; an entry a person changed is pinned and the inserter never touches it.</span></header>
        {view.entries.length ? (
          <ul className="issue__list">{view.entries.map((entry) => <EntryRow key={entry.story} entry={entry} door={door} take={take} />)}</ul>
        ) : <p className="issue__why" data-issue-empty>Nothing is in the issue yet. An issue with no entries cannot be approved.</p>}
      </section>
      <section className="issue__card" aria-labelledby="issue-out" data-issue-section="left-out">
        <header><h3 id="issue-out">Left out ({view.leftOut.length})</h3><span>Each with the reason. Restore brings back a Story a person removed.</span></header>
        {view.leftOut.length ? (
          <ul className="issue__list">{view.leftOut.map((item) => <LeftOutRow key={item.story} item={item} door={door} take={take} />)}</ul>
        ) : <p className="issue__why">Nothing was left out.</p>}
      </section>
      <div className="issue__actions">
        {isAdmin ? (
          <button type="button" className="issue__btn" data-primary="" disabled={approved} onClick={() => void door.approve().then(take)} data-issue-approve>
            <CircleCheck aria-hidden="true" size={16} /> {approved ? "Approved" : "Approve this version"}
          </button>
        ) : <p className="issue__why" data-issue-readonly>Only an admin approves an issue for its time.</p>}
      </div>
      {demoControls ? (
        <p className="issue__demo" data-issue-demo>
          Demo only, nothing is sent or stored. Show the inserter:
          <button type="button" className="issue__btn" onClick={() => setView(demoControls.arrive())}>A Story reaches the floor</button>
          <button type="button" className="issue__btn" onClick={() => setView(demoControls.rateDown())}>The last entry is rated down</button>
        </p>
      ) : null}
    </div>
  );
}

function EntryRow({ entry, door, take }: { entry: IssueEntry; door: IssueDoor; take: (answer: DoorAnswer) => void }) {
  const [mode, setMode] = useState<"idle" | "remove" | "edit">("idle");
  const [text, setText] = useState("");
  return (
    <li className="issue__row" data-issue-entry={entry.story} data-entry-owner={entry.owner} data-entry-pinned={entry.pinned}>
      <p className="issue__row-head">
        <span>{entry.title}</span>
        <span className="issue__mark" data-entry-owner-words>
          {entry.owner === "human" ? <UserPen aria-hidden="true" size={14} /> : <Bot aria-hidden="true" size={14} />}
          {entry.owner === "human" ? "A person's words" : "Written by the inserter"}{entry.pinned ? ", pinned" : ""}
        </span>
        {entry.stars ? <span className="issue__mark">{entry.stars} stars</span> : null}
      </p>
      <p className="issue__blurb">{entry.blurb}</p>
      {entry.why ? <p className="issue__why">{entry.why}. Added by {entry.addedBy}, {entry.addedAt}.</p> : null}
      {mode === "idle" ? (
        <div className="issue__actions">
          <button type="button" className="issue__btn" onClick={() => { setText(entry.blurb); setMode("edit"); }}><PencilLine aria-hidden="true" size={15} /> Rewrite</button>
          <button type="button" className="issue__btn" onClick={() => { setText(""); setMode("remove"); }}><X aria-hidden="true" size={15} /> Remove</button>
        </div>
      ) : (
        <form className="issue__form" onSubmit={(event) => {
          event.preventDefault();
          void (mode === "remove" ? door.remove(entry.story, text) : door.rewrite(entry.story, text)).then((answer) => { take(answer); if (answer.ok) setMode("idle"); });
        }}>
          <input className="issue__field" value={text} onChange={(event) => setText(event.target.value)} aria-label={mode === "remove" ? `Why ${entry.title} is removed` : `New words for ${entry.title}`}
            placeholder={mode === "remove" ? "Why? One line, needed" : "The entry's words"} autoFocus />
          <button type="submit" className="issue__btn" data-primary="">{mode === "remove" ? "Remove" : "Save and pin"}</button>
          <button type="button" className="issue__btn" onClick={() => setMode("idle")}>Cancel</button>
        </form>
      )}
    </li>
  );
}

function LeftOutRow({ item, door, take }: { item: LeftOut; door: IssueDoor; take: (answer: DoorAnswer) => void }) {
  return (
    <li className="issue__row" data-issue-left-out={item.story} data-left-out-kind={item.kind}>
      <p className="issue__row-head"><span>{item.title}</span><span className="issue__mark">{KIND_WORDS[item.kind]}</span></p>
      <p className="issue__why">{item.reason}{item.by ? `. Removed by ${item.by}, ${item.at}.` : "."}</p>
      {item.kind === "excluded" ? (
        <div className="issue__actions">
          <button type="button" className="issue__btn" onClick={() => void door.restore(item.story).then(take)}><Undo2 aria-hidden="true" size={15} /> Restore</button>
        </div>
      ) : null}
    </li>
  );
}
