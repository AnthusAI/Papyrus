"use client";

import { useState } from "react";
import { CheckIcon, EyeIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import type { StoryPreviewLinkResult } from "../lib/content-actions-client";
import { loadStoryPreviewLink } from "./story-preview-link-client";

type Answer = { status: "idle" | "asking" } | { status: "problem"; message: string } | { status: "answered"; link: StoryPreviewLinkResult; copied: boolean };

/**
 * Copies the address a person can read this unpublished Story at (PPY-2ce9d5). The site answers it when the button is pressed, never when a Story opens, and it is the same
 * answer `papyrus stories preview link` gives. The address and what it means stay on screen, so it can still be copied by hand where the browser refuses the clipboard.
 */
export function StoryPreviewLink({ lineageId, unsaved = false }: { lineageId: string; unsaved?: boolean }) {
  const [answer, setAnswer] = useState<Answer>({ status: "idle" });
  const copy = async () => {
    setAnswer({ status: "asking" });
    try {
      const link = await loadStoryPreviewLink(lineageId);
      const copied = link.url ? await Promise.resolve(navigator.clipboard?.writeText(link.url)).then(() => Boolean(navigator.clipboard), () => false) : false;
      setAnswer({ status: "answered", link, copied });
    } catch (error) {
      setAnswer({ status: "problem", message: error instanceof Error ? error.message : "The preview link could not be read." });
    }
  };
  const copied = answer.status === "answered" && answer.copied;
  return (
    <div className="space-y-1 text-sm" data-story-preview-link>
      <Button data-story-preview-link-copy disabled={answer.status === "asking"} onClick={() => { void copy(); }} size="sm" type="button" variant="secondary">
        {copied ? <CheckIcon aria-hidden="true" /> : <EyeIcon aria-hidden="true" />}
        {copied ? "Preview link copied" : "Copy preview link"}
      </Button>
      <div role="status">
        {answer.status === "answered" ? (
          <p className="text-muted-foreground" data-story-preview-link-state={answer.link.state}>
            {answer.link.url ? <><a className="break-all underline" data-story-preview-link-href href={answer.link.url} rel="noopener noreferrer" target="_blank">{answer.link.url}</a><br /></> : null}
            {answer.link.note}
            {answer.link.url && !answer.copied ? " The browser did not allow copying; copy the address above." : ""}
            {answer.link.url && unsaved ? " Your unsaved changes are not in the preview; save them first." : ""}
          </p>
        ) : null}
        {answer.status === "problem" ? <p data-story-preview-link-problem>{answer.message}</p> : null}
      </div>
    </div>
  );
}
