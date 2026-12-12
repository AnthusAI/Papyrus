"use client";
import "./delivery-draft-editor.css";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { CircleCheck, Megaphone, TriangleAlert } from "lucide-react";
import { Button } from "@/components/ui/button";
import { readDoor, type AnnouncementsDoor } from "../lib/announcement-lines";
import { announcementsDoor } from "../lib/announcements-door-client";
import { announcementsWriteDoor, type AnnouncementsWriteDoor } from "../lib/announcements-write-door-client";
import { formatWhen } from "../lib/announcements-model";
import { createDemoDraftStore } from "../lib/delivery-editor-demo";
import { loadDelivery, type Loaded } from "../lib/delivery-editor";
import { liveXLine, startThread, stepOf, type XStep } from "../lib/story-x-thread";
import { ThreadEditor } from "./delivery-thread-editor";

type Read = { status: "loading" } | { status: "problem"; text: string } | { status: "ready"; step: XStep; loaded: Loaded | null };

/**
 * The Story editor's "X announcement" step (PPY-0459bb): once the article is saved, the editor writes the X thread here, before the Story publishes, with the same thread editor the Announcements
 * page opens. The posts, the pictures from the article's illustrations with their alt text and the send time are saved with the Story as its X Delivery, a draft. A Story has one X announcement:
 * a thread replaces an automatic single post that has not gone, and is refused, in the backend's words, when a post already went. It reads when it opens and after each change, and never
 * subscribes to anything.
 */
export function StoryXThread({ lineageId, door, demo }: { lineageId: string; door: AnnouncementsDoor; demo: boolean }) {
  const store = useMemo(() => (demo ? createDemoDraftStore() : null), [demo]);
  const draftDoor: AnnouncementsDoor = store ? store.read : announcementsDoor;
  const writeDoor: AnnouncementsWriteDoor = store ? store.write : announcementsWriteDoor;
  const [read, setRead] = useState<Read>({ status: "loading" });
  const [started, setStarted] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);
  const [notice, setNotice] = useState<{ kind: "ok" | "refused"; text: string } | null>(null);
  const live = useRef(true);
  useEffect(() => { live.current = true; return () => { live.current = false; }; }, []);

  const open = useCallback(async (known?: string | null) => {
    try {
      if (known) {
        const loaded = await loadDelivery(draftDoor, known);
        if (live.current) setRead({ status: "ready", step: { kind: "thread", id: known }, loaded });
        return;
      }
      const line = liveXLine((await readDoor(door, "announcements_where", { story: lineageId })).announcements);
      const unsent = line !== null && !["sent", "sending", "withdrawn"].includes(line.state);
      const loaded = unsent ? await loadDelivery(draftDoor, line.id).catch(() => null) : null;
      const step = stepOf(line, Boolean(loaded?.thread && line?.lastEditor?.owner === "human"));
      if (live.current) setRead({ status: "ready", step, loaded });
    } catch (error) {
      if (live.current) setRead({ status: "problem", text: `The X announcement could not be read. ${error instanceof Error ? error.message : ""}`.trim() });
    }
  }, [door, draftDoor, lineageId]);
  useEffect(() => { void open(started); }, [open, started]);

  const start = async () => {
    setStarting(true);
    setNotice(null);
    const outcome = await startThread(writeDoor, lineageId);
    if (!live.current) return;
    setStarting(false);
    if (outcome.kind === "started") {
      setNotice({ kind: "ok", text: outcome.words });
      setStarted(outcome.id);
    } else {
      setNotice({ kind: "refused", text: outcome.message });
    }
  };

  return (
    <section className="dde-panel" aria-label="X announcement" data-story-x-thread data-story-x-thread-frame>
      <h3 className="dde-panel__title"><Megaphone aria-hidden="true" size={16} /> X announcement</h3>
      {read.status === "loading" ? (
        <>
          <p className="dde-quiet" data-x-thread-loading>Reading the X announcement of this Story…</p>
          <div className="dde-actions" aria-hidden="true" style={{ visibility: "hidden" }}><Button type="button" tabIndex={-1} disabled>Write the X thread</Button></div>
        </>
      ) : null}
      {read.status === "problem" ? <p className="dde-problem" role="alert" data-x-thread-problem><TriangleAlert aria-hidden="true" size={14} /> {read.text}</p> : null}
      {read.status === "ready" ? <Step read={read} starting={starting} onStart={() => void start()} door={draftDoor} writeDoor={writeDoor} onChanged={() => void open(started)} /> : null}
      {notice ? (
        <p className={notice.kind === "ok" ? "dde-quiet" : "dde-problem"} role={notice.kind === "ok" ? "status" : "alert"} data-x-thread-message={notice.kind}>
          {notice.kind === "ok" ? <CircleCheck aria-hidden="true" size={14} /> : <TriangleAlert aria-hidden="true" size={14} />} {notice.text}
        </p>
      ) : null}
    </section>
  );
}

function Step({ read, starting, onStart, door, writeDoor, onChanged }: {
  read: Extract<Read, { status: "ready" }>; starting: boolean; onStart: () => void; door: AnnouncementsDoor; writeDoor: AnnouncementsWriteDoor; onChanged: () => void;
}) {
  const { step, loaded } = read;
  const write = (words: string, label: string) => (
    <>
      <p className="dde-quiet" data-x-thread-state={step.kind}>{words}</p>
      <div className="dde-actions">
        <Button type="button" data-x-thread-start disabled={starting} onClick={onStart}>{starting ? "Starting…" : label}</Button>
      </div>
    </>
  );
  if (step.kind === "none") return write("There is no X announcement for this Story yet. Write the thread now and it goes out when the Story publishes, at the time you set.", "Write the X thread");
  if (step.kind === "single") return write(`An automatic single post is waiting (${step.line.words}). A thread you write replaces it, so exactly one post goes out.`, "Write the X thread instead");
  if (step.kind === "announced") {
    return <p className="dde-quiet" data-x-thread-state="announced">This Story was already announced on X{step.line.resultUrl ? <> at <a href={step.line.resultUrl}>{step.line.resultUrl}</a></> : null}. A thread would be a second announcement.</p>;
  }
  if (step.kind === "withdrawn") return <p className="dde-quiet" data-x-thread-state="withdrawn">The X announcement of this Story was withdrawn. A thread would start a new announcement, which is not made here.</p>;
  if (!loaded) return <p className="dde-quiet" data-x-thread-state="thread">Reading the thread…</p>;
  return (
    <div data-x-thread-state="thread" data-delivery={loaded.id}>
      <p className="dde-quiet">
        This thread goes out when the Story publishes{loaded.releaseAt ? <>, at {formatWhen(loaded.releaseAt)}</> : null}, under the publication&apos;s review, whatever the Story&apos;s rating.
      </p>
      <ThreadEditor deliveryId={loaded.id} door={door} writeDoor={writeDoor} loaded={loaded} onChanged={onChanged} />
    </div>
  );
}
