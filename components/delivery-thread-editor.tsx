"use client";
import "./delivery-draft-editor.css";
import "./delivery-thread-editor.css";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowDown, ArrowUp, Bot, CalendarClock, CircleCheck, CircleX, Coins, ImageOff, ImagePlus, Images, Layers, Pencil, Plus, Replace, Save, Trash2, TriangleAlert,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import type { AnnouncementsDoor } from "../lib/announcement-lines";
import type { AnnouncementsWriteDoor } from "../lib/announcements-write-door-client";
import { formatWhen } from "../lib/announcements-model";
import { staleWords, type Loaded } from "../lib/delivery-editor";
import {
  POST_CHECK_NAMES, WHOLE_CHECK_NAMES, addPostAfter, attachPicture, browserZone, canMove, canRemove, changeAlt, changeText, costLine, isLinkPost, loadThread, movePost,
  pickerValue, pictureName, pictureUsedBy, previewThread, problemsByPost, removePicture, removePost, samePosts, saveThread, scheduleDelivery, whenInZone,
  type Illustration, type ScheduleOutcome, type ThreadDocument, type ThreadPost, type ThreadPreview, type ThreadPreviewPost,
} from "../lib/delivery-thread-editor";
import { cn } from "../lib/utils";
import { VersionsPanel } from "./delivery-versions-panel";

const PREVIEW_DELAY_MS = 250;
const EDITABLE_STATES = ["drafted", "ready", "blocked"];

type Notice = { kind: "saved" | "unchanged" | "stale" | "locked" | "refused"; text: string } | null;
type PreviewState = { status: "loading" } | { status: "problem"; text: string } | { status: "ready"; value: ThreadPreview };
type Refusal = { byPost: Map<number, string[]>; whole: string[] };

const KIND_WORDS: Record<string, string> = { lead: "Lead", illustration: "Picture post", summary: "Summary", link: "Link post" };

/** A picture's thumbnail. A Story's picture lives on the site, so one the console cannot reach shows its name in its place. */
function Thumbnail({ source, className }: { source: string; className?: string }) {
  const [failed, setFailed] = useState(false);
  if (failed || !source) return <span className={cn("dtd-thumb dtd-thumb--missing", className)} aria-hidden="true"><Images size={18} /></span>;
  // eslint-disable-next-line @next/next/no-img-element
  return <img className={cn("dtd-thumb", className)} src={source} alt="" onError={() => setFailed(true)} />;
}

function Meter({ shown, text }: { shown: ThreadPreviewPost | undefined; text: string }) {
  if (!shown || shown.text !== text.trim()) return <span className="dtd-meter dtd-meter--waiting" data-card-meter="waiting">Counting…</span>;
  return (
    <span className="dtd-meter" data-card-meter data-over={String(shown.over > 0)}>
      {shown.over ? <TriangleAlert aria-hidden="true" size={13} /> : <CircleCheck aria-hidden="true" size={13} />}
      {shown.weight} of {shown.limit}{shown.over ? `, ${shown.over} over` : ""}
    </span>
  );
}

function CheckChip({ name, passed, label }: { name: string; passed: boolean; label: string }) {
  return (
    <li className="dtd-chip" data-post-check={name} data-passed={String(passed)}>
      {passed ? <CircleCheck aria-hidden="true" size={13} /> : <CircleX aria-hidden="true" size={13} />}
      <span>{label}</span><span className="dtd-chip__verdict">{passed ? "Passed" : "Failed"}</span>
    </li>
  );
}

function XPost({ shown }: { shown: ThreadPreviewPost }) {
  return (
    <li className="dtd-x__post" data-x-post={shown.label} data-passed={String(shown.passed)}>
      <span className="dtd-x__rail" aria-hidden="true"><span className="dtd-x__avatar"><Bot size={16} /></span><span className="dtd-x__line" /></span>
      <div className="dtd-x__body">
        <p className="dtd-x__meta"><strong data-x-label>{shown.label}</strong><span>{KIND_WORDS[shown.kind] ?? shown.kind}</span></p>
        <p className="dtd-x__text" data-x-text>{shown.text || "No words yet"}</p>
        {shown.picture?.source ? (
          <div className="dtd-x__media" data-x-picture>
            <Thumbnail source={shown.picture.source} className="dtd-x__image" />
            {shown.picture.alt ? <span className="dtd-x__alt" data-x-alt title={shown.picture.alt}>ALT</span> : <span className="dtd-x__alt dtd-x__alt--missing" data-x-alt-missing>No ALT</span>}
          </div>
        ) : null}
        <p className="dtd-x__weight" data-x-weight data-over={String(shown.over > 0)}>
          {shown.over ? <TriangleAlert aria-hidden="true" size={13} /> : <CircleCheck aria-hidden="true" size={13} />}
          X weight {shown.weight} of {shown.limit}{shown.over ? `, ${shown.over} over` : ""}
        </p>
        <ul className="dtd-chips">{shown.checks.map((check) => <CheckChip key={check.name} name={check.name} passed={check.passed} label={POST_CHECK_NAMES[check.name] ?? check.name} />)}</ul>
        {shown.checks.flatMap((check) => check.problems).map((problem) => <p className="dtd-x__problem" key={problem} data-x-problem><TriangleAlert aria-hidden="true" size={13} /> {problem}</p>)}
      </div>
    </li>
  );
}

function ThreadPreviewPanel({ state }: { state: PreviewState }) {
  return (
    <section className="dde-panel" aria-label="X preview" data-thread-preview>
      <h2 className="dde-panel__title">How X shows it</h2>
      {state.status === "loading" ? <p className="dde-quiet" data-preview-loading>Reading the preview…</p> : null}
      {state.status === "problem" ? <p className="dde-problem" role="alert" data-preview-problem><TriangleAlert aria-hidden="true" size={14} /> {state.text}</p> : null}
      {state.status === "ready" ? (
        <>
          <div className="dtd-summary" data-thread-summary>
            <p className="dde-verdict" data-preview-verdict={state.value.passed ? "passed" : "failed"}>
              {state.value.passed ? <CircleCheck aria-hidden="true" size={14} /> : <CircleX aria-hidden="true" size={14} />}
              {state.value.passed ? "Every check passed" : "A check failed: this thread would not go as written"}
            </p>
            <p className="dtd-cost" data-thread-cost data-priced={String(state.value.estimate.total !== null && !state.value.estimate.missing.length && !state.value.estimate.unavailable)}>
              <Coins aria-hidden="true" size={14} /> {costLine(state.value)}
            </p>
            <ul className="dde-checks" data-thread-checks>
              {state.value.checks.map((check) => (
                <li className="dde-check" key={check.name} data-thread-check={check.name} data-passed={String(check.passed)}>
                  <span className="dde-check__head">
                    {check.passed ? <CircleCheck aria-hidden="true" size={14} /> : <CircleX aria-hidden="true" size={14} />}
                    <strong>{WHOLE_CHECK_NAMES[check.name] ?? check.name}</strong><span>{check.passed ? "Passed" : "Failed"}</span>
                  </span>
                  {check.problems.map((problem) => <span className="dde-check__problem" key={problem}>{problem}</span>)}
                </li>
              ))}
              {state.value.rules ? (
                <li className="dde-check" data-thread-check="rules" data-passed={String(state.value.rules.passed)}>
                  <span className="dde-check__head">
                    {state.value.rules.passed ? <CircleCheck aria-hidden="true" size={14} /> : <CircleX aria-hidden="true" size={14} />}
                    <strong>{WHOLE_CHECK_NAMES.rules}</strong><span>{state.value.rules.passed ? "Passed" : "Failed"}</span>
                  </span>
                  {state.value.rules.problems.map((problem) => <span className="dde-check__problem" key={problem}>{problem}</span>)}
                </li>
              ) : null}
            </ul>
          </div>
          <ol className="dtd-x" aria-label="The thread, post by post" data-x-thread>
            {state.value.posts.map((shown) => <XPost key={shown.label} shown={shown} />)}
          </ol>
        </>
      ) : null}
    </section>
  );
}

type CardProps = {
  index: number; total: number; post: ThreadPost; posts: ThreadPost[]; illustrations: Illustration[]; shown: ThreadPreviewPost | undefined; problems: string[]; chooserOpen: boolean;
  onText: (text: string) => void; onAlt: (alt: string) => void; onMove: (direction: -1 | 1) => void; onAdd: () => void; onRemove: () => void;
  onToggleChooser: () => void; onChoose: (illustration: Illustration) => void; onDetach: () => void;
};

function PostCard({ index, total, post, posts, illustrations, shown, problems, chooserOpen, onText, onAlt, onMove, onAdd, onRemove, onToggleChooser, onChoose, onDetach }: CardProps) {
  const number = index + 1;
  const link = isLinkPost(post);
  const textId = `thread-post-${post.key}-text`;
  const altId = `thread-post-${post.key}-alt`;
  const freeCount = illustrations.filter((entry) => pictureUsedBy(posts, entry.source, index) === null).length;
  return (
    <li className="dtd-card" data-thread-card={number} data-card-key={post.key} data-post-kind={post.kind}>
      <div className="dtd-card__head">
        <h3 className="dtd-card__title">Post {number} of {total}<span className="dde-tag">{KIND_WORDS[post.kind] ?? post.kind}</span></h3>
        <Meter shown={shown} text={post.text} />
        <span className="dtd-card__tools" role="group" aria-label={`Actions for post ${number}`}>
          <Button type="button" variant="ghost" size="icon-sm" aria-label={`Move post ${number} up`} disabled={!canMove(posts, index, -1)} onClick={() => onMove(-1)} data-post-up><ArrowUp aria-hidden="true" /></Button>
          <Button type="button" variant="ghost" size="icon-sm" aria-label={`Move post ${number} down`} disabled={!canMove(posts, index, 1)} onClick={() => onMove(1)} data-post-down><ArrowDown aria-hidden="true" /></Button>
          <Button type="button" variant="ghost" size="icon-sm" aria-label={link ? `Add a post before the link post (post ${number})` : `Add a post after post ${number}`} onClick={onAdd} data-post-add><Plus aria-hidden="true" /></Button>
          <Button type="button" variant="ghost" size="icon-sm" aria-label={`Delete post ${number}`} disabled={!canRemove(posts, index)} onClick={onRemove} data-post-delete><Trash2 aria-hidden="true" /></Button>
        </span>
      </div>
      <label className="dde-field" htmlFor={textId}>
        <span className="dde-field__label">Text of post {number} of {total}</span>
        <Textarea id={textId} data-post-text rows={3} value={post.text} onChange={(event) => onText(event.target.value)} spellCheck />
      </label>
      {link ? <p className="dde-quiet" data-post-link-note>This is the link post: it stays last and carries the Story&apos;s link.</p> : null}

      {post.picture ? (
        <div className="dtd-picture" data-post-picture={post.picture.source}>
          <Thumbnail source={post.picture.source} />
          <div className="dtd-picture__fields">
            <p className="dtd-picture__name"><strong>{pictureName(post.picture.source)}</strong> <span className="dtd-alt-badge" data-picture-badge>ALT</span></p>
            <label className="dde-field" htmlFor={altId}>
              <span className="dde-field__label">Alt text for the picture of post {number}</span>
              <Input id={altId} data-post-alt value={post.picture.alt} onChange={(event) => onAlt(event.target.value)} aria-invalid={!post.picture.alt.trim()} />
            </label>
            <span className="dde-actions">
              <Button type="button" variant="outline" size="sm" onClick={onToggleChooser} aria-expanded={chooserOpen} data-picture-replace><Replace aria-hidden="true" data-icon="inline-start" /> Replace picture</Button>
              <Button type="button" variant="outline" size="sm" onClick={onDetach} data-picture-remove><ImageOff aria-hidden="true" data-icon="inline-start" /> Remove picture</Button>
            </span>
          </div>
        </div>
      ) : (
        <span className="dde-actions">
          <Button type="button" variant="outline" size="sm" onClick={onToggleChooser} aria-expanded={chooserOpen} disabled={!illustrations.length || !freeCount} data-picture-attach>
            <ImagePlus aria-hidden="true" data-icon="inline-start" /> Attach a picture
          </Button>
          {!illustrations.length ? <span className="dde-quiet">The Story has no published illustrations to attach.</span> : !freeCount ? <span className="dde-quiet">Every illustration is on a post already.</span> : null}
        </span>
      )}

      {chooserOpen ? (
        <ul className="dtd-chooser" aria-label={`Pictures of the Story for post ${number}`} data-picture-chooser>
          {illustrations.map((entry) => {
            const used = pictureUsedBy(posts, entry.source, index);
            const name = entry.alt || pictureName(entry.source);
            return (
              <li key={entry.source}>
                <button type="button" className="dtd-choice" data-illustration={entry.source} disabled={used !== null || post.picture?.source === entry.source} aria-label={`Use ${name} on post ${number}`} onClick={() => onChoose(entry)}>
                  <Thumbnail source={entry.source} />
                  <span className="dtd-choice__words"><strong>{pictureName(entry.source)}</strong><span>{entry.alt || "No alt text yet"}</span>{used !== null ? <span>On post {used}</span> : post.picture?.source === entry.source ? <span>On this post</span> : null}</span>
                </button>
              </li>
            );
          })}
        </ul>
      ) : null}

      {problems.length ? (
        <ul className="dtd-refused" role="alert" aria-label={`Why post ${number} was not saved`} data-post-problems={number}>
          {problems.map((problem) => <li key={problem}><TriangleAlert aria-hidden="true" size={14} /> {problem}</li>)}
        </ul>
      ) : null}
    </li>
  );
}

function SchedulePanel({ deliveryId, writeDoor, state, releaseAt, lockAt, onMoved }: { deliveryId: string; writeDoor: AnnouncementsWriteDoor; state: string | null; releaseAt: string | null; lockAt: string | null; onMoved: (outcome: ScheduleOutcome & { kind: "scheduled" }) => void }) {
  const zone = useMemo(() => browserZone(), []);
  const [picked, setPicked] = useState(() => pickerValue(releaseAt, zone));
  const [busy, setBusy] = useState(false);
  const [outcome, setOutcome] = useState<ScheduleOutcome | null>(null);
  const editable = state === null || EDITABLE_STATES.includes(state);
  const inputId = "thread-schedule-at";
  const set = async () => {
    setBusy(true);
    setOutcome(null);
    const answer = await scheduleDelivery(writeDoor, deliveryId, picked, zone);
    setBusy(false);
    setOutcome(answer);
    if (answer.kind === "scheduled") onMoved(answer);
  };
  return (
    <section className="dde-panel" aria-label="Send time" data-thread-schedule>
      <h2 className="dde-panel__title"><CalendarClock aria-hidden="true" size={16} /> Send time</h2>
      <p className="dde-quiet" data-schedule-current>
        {releaseAt ? <>Goes out {whenInZone(releaseAt, zone)}{lockAt ? `, locks ${whenInZone(lockAt, zone)}` : ""}.</> : "No send time is set."}
      </p>
      {editable ? null : <p className="dde-quiet" data-schedule-closed><TriangleAlert aria-hidden="true" size={14} /> This Delivery is {state}: it is not scheduled again.</p>}
      <label className="dde-field" htmlFor={inputId}>
        <span className="dde-field__label">Date and time to send, in your time zone ({zone})</span>
        <Input id={inputId} data-schedule-input type="datetime-local" value={picked} onChange={(event) => { setPicked(event.target.value); setOutcome(null); }} disabled={!editable} />
      </label>
      <div className="dde-actions">
        <Button type="button" onClick={() => void set()} disabled={!editable || busy || !picked} data-schedule-set><CalendarClock aria-hidden="true" data-icon="inline-start" /> {busy ? "Scheduling…" : "Set the send time"}</Button>
      </div>
      {outcome?.kind === "scheduled" ? (
        <div className="dde-notice dde-notice--saved" role="status" data-schedule-message="scheduled">
          <p><CircleCheck aria-hidden="true" size={14} /> Goes out {whenInZone(outcome.releaseAt, zone)}.</p>
          {outcome.conflicts.length ? (
            <ul className="dtd-conflicts" data-schedule-conflicts>
              {outcome.conflicts.map((conflict) => <li key={conflict} data-schedule-conflict><TriangleAlert aria-hidden="true" size={14} /> {conflict}</li>)}
            </ul>
          ) : outcome.minutes ? <p className="dde-quiet" data-schedule-clear>It is at least {outcome.minutes} minutes from every other post of the account.</p> : null}
        </div>
      ) : null}
      {outcome?.kind === "refused" ? <p className="dde-problem" role="alert" data-schedule-message="refused"><TriangleAlert aria-hidden="true" size={14} /> {outcome.message}</p> : null}
    </section>
  );
}

/**
 * The editor of an X thread (PPY-151d6e): the posts as cards to edit, add to, delete, move and give pictures, beside how X will show the thread and a control for when it goes out. One
 * Save makes one version of the whole thread; the backend refuses it with every problem in words, and each is shown beside the post it names. The preview follows the posts as they are
 * changed (after a short pause) and nothing is saved until the editor saves. It reads when it opens and when the posts change, and never subscribes to anything.
 */
export function ThreadEditor({ deliveryId, door, writeDoor, loaded, onChanged }: { deliveryId: string; door: AnnouncementsDoor; writeDoor: AnnouncementsWriteDoor; loaded: Loaded; onChanged: () => void }) {
  const [doc, setDoc] = useState<ThreadDocument | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [posts, setPosts] = useState<ThreadPost[]>([]);
  const [base, setBase] = useState<ThreadPost[]>([]);
  const [notice, setNotice] = useState<Notice>(null);
  const [refusal, setRefusal] = useState<Refusal | null>(null);
  const [saving, setSaving] = useState(false);
  const [chooser, setChooser] = useState<string | null>(null);
  const [preview, setPreview] = useState<PreviewState>({ status: "loading" });
  const [schedule, setSchedule] = useState<{ releaseAt: string | null; lockAt: string | null }>({ releaseAt: loaded.releaseAt, lockAt: loaded.lockAt });
  const live = useRef(true);
  const asked = useRef(0);
  const focusKey = useRef<string | null>(null);
  const root = useRef<HTMLDivElement | null>(null);
  useEffect(() => { live.current = true; return () => { live.current = false; }; }, []);

  const open = useCallback(async (version?: number, keepPosts = false) => {
    try {
      const answer = await loadThread(door, deliveryId, version);
      if (!live.current) return null;
      setDoc(answer);
      if (!keepPosts) {
        setPosts(answer.posts);
        if (version === undefined || version === answer.headVersion) setBase(answer.posts);
      }
      setProblem(null);
      return answer;
    } catch (error) {
      if (live.current) setProblem(`This thread could not be read. ${error instanceof Error ? error.message : ""}`.trim());
      return null;
    }
  }, [door, deliveryId]);
  useEffect(() => { void open(); }, [open]);

  useEffect(() => {
    if (!doc) return undefined;
    const ticket = ++asked.current;
    setPreview((current) => (current.status === "ready" ? current : { status: "loading" }));
    const timer = setTimeout(() => {
      previewThread(door, deliveryId, posts).then(
        (value) => { if (live.current && ticket === asked.current) setPreview({ status: "ready", value }); },
        (error) => { if (live.current && ticket === asked.current) setPreview({ status: "problem", text: `The preview could not be read. ${error instanceof Error ? error.message : ""}`.trim() }); },
      );
    }, PREVIEW_DELAY_MS);
    return () => clearTimeout(timer);
  }, [door, deliveryId, doc, posts]);

  useEffect(() => {
    if (!focusKey.current) return;
    const target = root.current?.querySelector<HTMLTextAreaElement>(`[data-card-key="${focusKey.current}"] [data-post-text]`);
    focusKey.current = null;
    target?.focus();
  }, [posts]);

  const dirty = doc ? !samePosts(posts, base) : false;
  const edit = (next: ThreadPost[]) => { setPosts(next); setNotice(null); setRefusal(null); };

  const save = async (replaces: number) => {
    setSaving(true);
    setNotice(null);
    setRefusal(null);
    const outcome = await saveThread(writeDoor, deliveryId, replaces, posts, (named, details) => staleWords(named, details, formatWhen));
    if (!live.current) return;
    setSaving(false);
    if (outcome.kind === "saved") {
      const answer = await loadThread(door, deliveryId).catch(() => null);
      if (!live.current) return;
      if (answer) { setDoc(answer); setPosts(answer.posts); setBase(answer.posts); }
      setNotice({ kind: "saved", text: `Saved as version ${outcome.version}. The posts are yours now: a later machine redraft keeps them.` });
      onChanged();
    } else if (outcome.kind === "unchanged") {
      setNotice({ kind: "unchanged", text: `Nothing changed: these are the posts of version ${outcome.version}.` });
    } else if (outcome.kind === "refused") {
      setNotice({ kind: "refused", text: outcome.message });
      setRefusal(problemsByPost(outcome.problems));
    } else {
      setNotice({ kind: outcome.kind, text: outcome.message });
    }
  };

  const openNewest = async () => { setNotice(null); setRefusal(null); await open(); onChanged(); };
  const keepMineAndSave = async () => {
    const answer = await open(undefined, true);
    if (answer) await save(answer.headVersion);
  };
  const openVersion = async (version: number) => {
    const answer = await open(version);
    if (answer) { setNotice(null); setRefusal(null); }
  };

  if (problem) return <p className="dde-problem" role="alert" data-draft-problem><TriangleAlert aria-hidden="true" size={14} /> {problem}</p>;
  if (!doc) return <p className="dde-quiet" role="status" aria-busy="true" data-draft-loading>Reading the thread…</p>;

  const replaces = doc.headVersion;
  const shownAt = (index: number): ThreadPreviewPost | undefined => (preview.status === "ready" ? preview.value.posts[index] : undefined);
  return (
    <div className="dtd" data-thread-editor ref={root}>
      <div className="dde-grid">
        <section className="dde-panel" aria-label="Posts" data-thread-posts>
          <h2 className="dde-panel__title"><Layers aria-hidden="true" size={16} /> Thread, {posts.length} {posts.length === 1 ? "post" : "posts"}</h2>
          <ol className="dtd-cards">
            {posts.map((post, index) => (
              <PostCard
                key={post.key} index={index} total={posts.length} post={post} posts={posts} illustrations={doc.illustrations} shown={shownAt(index)}
                problems={refusal?.byPost.get(index + 1) ?? []} chooserOpen={chooser === post.key}
                onText={(text) => edit(changeText(posts, index, text))} onAlt={(alt) => edit(changeAlt(posts, index, alt))}
                onMove={(direction) => edit(movePost(posts, index, direction))}
                onAdd={() => { const added = addPostAfter(posts, index); focusKey.current = added.key; edit(added.posts); }}
                onRemove={() => { setChooser(null); edit(removePost(posts, index)); }}
                onToggleChooser={() => setChooser(chooser === post.key ? null : post.key)}
                onChoose={(entry) => { setChooser(null); edit(attachPicture(posts, index, entry)); }}
                onDetach={() => { setChooser(null); edit(removePicture(posts, index)); }}
              />
            ))}
          </ol>
          {refusal?.whole.length ? (
            <ul className="dtd-refused" role="alert" aria-label="Why the thread was not saved" data-thread-problems>
              {refusal.whole.map((entry) => <li key={entry}><TriangleAlert aria-hidden="true" size={14} /> {entry}</li>)}
            </ul>
          ) : null}
          <p className="dde-quiet" data-draft-dirty={String(dirty)}>
            {dirty ? <><Pencil aria-hidden="true" size={14} /> Unsaved changes. Saving makes version {replaces + 1}, which replaces version {replaces}.</> : <><CircleCheck aria-hidden="true" size={14} /> These are the posts of version {replaces}.</>}
          </p>
          <div className="dde-actions">
            <Button type="button" data-draft-save disabled={!dirty || saving} onClick={() => void save(replaces)}>
              <Save aria-hidden="true" data-icon="inline-start" /> {saving ? "Saving…" : "Save new version"}
            </Button>
            <Button type="button" variant="outline" disabled={!dirty || saving} onClick={() => { setPosts(base); setNotice(null); setRefusal(null); setChooser(null); }} data-draft-revert>Discard changes</Button>
          </div>
          {notice ? (
            <div className={cn("dde-notice", `dde-notice--${notice.kind}`)} role={notice.kind === "saved" || notice.kind === "unchanged" ? "status" : "alert"} data-draft-message={notice.kind}>
              <p>{notice.kind === "saved" || notice.kind === "unchanged" ? <CircleCheck aria-hidden="true" size={14} /> : <TriangleAlert aria-hidden="true" size={14} />} {notice.text}</p>
              {notice.kind === "stale" ? (
                <p className="dde-actions">
                  <Button type="button" variant="outline" size="sm" onClick={() => void openNewest()} data-draft-open-newest>Open the newest version</Button>
                  <Button type="button" variant="outline" size="sm" onClick={() => void keepMineAndSave()} data-draft-keep-mine>Keep my posts and save them as the next version</Button>
                </p>
              ) : null}
            </div>
          ) : null}
        </section>
        <div className="dtd-side">
          <ThreadPreviewPanel state={preview} />
          <SchedulePanel
            deliveryId={deliveryId} writeDoor={writeDoor} state={loaded.state} releaseAt={schedule.releaseAt} lockAt={schedule.lockAt}
            onMoved={(moved) => setSchedule({ releaseAt: moved.releaseAt, lockAt: moved.lockAt })}
          />
        </div>
      </div>
      <VersionsPanel loaded={loaded} onUse={(version) => void openVersion(version)} />
    </div>
  );
}
