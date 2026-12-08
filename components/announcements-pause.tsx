"use client";

import { Check, CirclePause, CirclePlay, TriangleAlert } from "lucide-react";
import { useState } from "react";
import type { AnnouncementsApi } from "../lib/announcements-client";
import { failureText, pauseHistoryWords, pauseText, type AnnouncementFailure, type PauseState } from "../lib/announcements-model";

type Notice = { kind: "ok" | "problem"; text: string } | null;

/**
 * The announcements pause: whether announcements are paused, who paused them, when and why, and the button that pauses or resumes them. A person pauses and resumes (the site's
 * function lets only an admin change it; editors read), and may say why. The reason is kept with the pause, and after a resume the page still shows the last pause and the last
 * resume (who, when, why), so a pause and a resume can be checked later. `onChanged` runs after a change, so the page reads the settings again.
 */
export function AnnouncementsPauseCard({ api, pause, canChange, onChanged }: { api: AnnouncementsApi; pause: PauseState; canChange: boolean; onChanged: () => Promise<void> | void }) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<Notice>(null);
  const history = pauseHistoryWords(pause);

  const change = async (paused: boolean) => {
    setBusy(true);
    setNotice(null);
    try {
      const result = await api("announcementsPause", { paused, ...(reason.trim() ? { reason: reason.trim() } : {}) });
      if (result.ok === false) {
        setNotice({ kind: "problem", text: failureText(result as AnnouncementFailure) });
        return;
      }
      setReason("");
      await onChanged();
      setNotice({ kind: "ok", text: paused ? "Announcements are paused." : "Announcements are running again." });
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <section className="announcements__pause" data-announcements-pause data-paused={pause.paused ? "true" : "false"} aria-labelledby="ann-pause">
        {pause.paused ? <CirclePause aria-hidden="true" size={22} /> : <CirclePlay aria-hidden="true" size={22} />}
        <div>
          <strong id="ann-pause">{pause.paused ? "Announcements are paused" : "Announcements are not paused"}</strong>
          <p data-announcements-pause-text>{pauseText(pause)}</p>
          {history.map((line) => <p className="announcements__quiet" data-announcements-pause-history={line.kind} key={line.kind}>{line.text}</p>)}
        </div>
        <div className="announcements__actions">
          {canChange ? (
            <label className="announcements__field announcements__field--narrow">
              <span>Why (kept with the {pause.paused ? "resume" : "pause"})</span>
              <input type="text" value={reason} maxLength={200} disabled={busy} data-announcements-pause-reason placeholder={pause.paused ? "Why it is safe to resume" : "Why you are pausing"}
                onChange={(event) => setReason(event.target.value)} />
            </label>
          ) : null}
          <button type="button" className="announcements__button" disabled={!canChange || busy} onClick={() => void change(!pause.paused)} data-announcements-pause-switch>
            {pause.paused ? <><CirclePlay aria-hidden="true" size={16} /> Resume announcements</> : <><CirclePause aria-hidden="true" size={16} /> Pause announcements</>}
          </button>
        </div>
      </section>
      {notice ? <p className="announcements__notice" data-kind={notice.kind} role="status" data-announcements-pause-message>{notice.kind === "ok" ? <Check aria-hidden="true" size={18} /> : <TriangleAlert aria-hidden="true" size={18} />} {notice.text}</p> : null}
    </>
  );
}
