import { storyPreviewLink, type StoryPreviewLinkResult } from "../lib/content-actions-client";
import { isLocalPreviewEnabled } from "../lib/local-preview";
import { computedPublicId } from "../lib/story-public-id";

/** The Story's public draft-preview address, from the Stories operation table's `preview_link` (the CLI's and MCP's `stories preview link`). The local preview names an example address. */
export async function loadStoryPreviewLink(lineageId: string): Promise<StoryPreviewLinkResult> {
  if (!isLocalPreviewEnabled()) return storyPreviewLink(lineageId);
  return {
    ok: true, lineageId, state: "draft-preview", url: `https://publication.example/articles/${computedPublicId(lineageId)}/`,
    note: "Anyone with this address can read the draft; it is marked DRAFT and is never indexed, listed or announced. Publishing the Story makes the same address the live page.",
  };
}
