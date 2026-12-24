"use client";

import { CircleCheck, TriangleAlert } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { callAnnouncements } from "../lib/announcements-client";
import { LINKEDIN_STATE_STORAGE_KEY, failureText, linkedInCallbackUrl, type LinkedInStatus } from "../lib/announcements-model";
import { getPublicNewsroomBasePath, newsroomHref } from "../lib/newsroom-base-path";

type Outcome = { kind: "working" } | { kind: "connected"; status: LinkedInStatus } | { kind: "problem"; text: string };

/** Finishes the connection: checks the state the browser kept, then asks the announcements function to exchange the code. */
export function LinkedInCallback() {
  const [outcome, setOutcome] = useState<Outcome>({ kind: "working" });
  useEffect(() => {
    void (async () => {
      const query = new URLSearchParams(window.location.search);
      const kept = window.sessionStorage.getItem(LINKEDIN_STATE_STORAGE_KEY);
      window.sessionStorage.removeItem(LINKEDIN_STATE_STORAGE_KEY);
      if (query.get("error")) return setOutcome({ kind: "problem", text: `LinkedIn did not connect the account: ${query.get("error_description") ?? query.get("error")}` });
      const code = query.get("code");
      const state = query.get("state");
      if (!code || !state) return setOutcome({ kind: "problem", text: "LinkedIn did not send back a code. Choose Connect LinkedIn again." });
      if (!kept || kept !== state) return setOutcome({ kind: "problem", text: "This connection did not start in this browser. Choose Connect LinkedIn again." });
      const result = await callAnnouncements<{ status: LinkedInStatus }>("announcementsLinkedInComplete", {
        code, state, redirectUri: linkedInCallbackUrl(window.location.origin, getPublicNewsroomBasePath()),
      });
      setOutcome(result.ok ? { kind: "connected", status: result.status } : { kind: "problem", text: failureText(result) });
    })();
  }, []);

  return (
    <main className="announcements-callback" data-linkedin-callback={outcome.kind}>
      {outcome.kind === "working" ? <p>Finishing the connection with LinkedIn…</p> : null}
      {outcome.kind === "connected" ? <p role="status"><CircleCheck aria-hidden="true" size={20} /> Connected to LinkedIn{outcome.status.authorType === "organization" && outcome.status.authorId ? ` as Company Page ${outcome.status.authorId}` : ""}.</p> : null}
      {outcome.kind === "problem" ? <p role="alert"><TriangleAlert aria-hidden="true" size={20} /> {outcome.text}</p> : null}
      <Link href={newsroomHref("administration", "announcements")}>Back to Announcements</Link>
    </main>
  );
}
