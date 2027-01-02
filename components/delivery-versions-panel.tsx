"use client";

import { History, Lock } from "lucide-react";
import { formatWhen } from "../lib/announcements-model";
import { ownerMark, ownerWords, type Loaded, type VersionLine } from "../lib/delivery-editor";
import { MarkIcon } from "./announcement-marks";

/** The versions a Delivery keeps, newest first, each with who saved it, and a way to start from its words (shared by the words editor and the thread editor). */
export function VersionsPanel({ loaded, onUse }: { loaded: Loaded; onUse: (version: number) => void }) {
  return (
    <section className="dde-panel" aria-label="Versions" data-draft-versions>
      <h2 className="dde-panel__title"><History aria-hidden="true" size={16} /> Versions</h2>
      {loaded.lockedVersion ? <p className="dde-quiet" data-draft-locked><Lock aria-hidden="true" size={14} /> Version {loaded.lockedVersion} is locked to go.</p> : null}
      {loaded.versions.length === 0 ? <p className="dde-quiet">No words have been saved yet.</p> : null}
      <ul className="dde-versions">
        {loaded.versions.map((entry: VersionLine) => {
          const pinned = entry.blocks.filter((block) => block.pinned).length;
          return (
            <li className="dde-version" key={entry.number} data-version={entry.number} data-owner={entry.owner}>
              <span className="dde-version__head">
                <strong>Version {entry.number}</strong>
                {entry.number === loaded.version ? <span className="dde-tag">Newest</span> : null}
                <span className="dde-version__who"><MarkIcon mark={ownerMark(entry)} /> {ownerWords(entry)}</span>
              </span>
              <span className="dde-quiet">{formatWhen(entry.at)}{entry.replaces ? `, replaced version ${entry.replaces}` : ""}{pinned ? `, ${pinned} ${pinned === 1 ? "block" : "blocks"} pinned` : ""}</span>
              <button type="button" className="dde-link" onClick={() => onUse(entry.number)} data-version-use>Use these words</button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
