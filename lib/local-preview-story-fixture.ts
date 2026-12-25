import type { AnnouncementEntry } from "./announcement-lines";
import { isLocalPreviewEnabled } from "./local-preview";

/**
 * Local preview only: real Stories for the board and the detail pane, instead of the invented sample. `PAPYRUS_STORY_FIXTURE` names a JSON file in the
 * shapes `papyrus stories list`, `papyrus stories show` and `papyrus announcements stories list` print; the newsroom layout puts it on the page and the preview's seed reads it from there.
 * Keep the file under `.local-preview/` (gitignored): it holds unpublished drafts.
 */
export const STORY_FIXTURE_SCHEMA = "papyrus-story-board-fixture/1";

export type StoryFixtureRow = {
  id: string; lineageId: string; title: string; headline?: string | null; dek?: string | null; slug: string; section: string | null; type: string;
  stage: string; status: string; language?: string | null; starRating?: number | null; updatedAt: string; publishedAt?: string | null;
  translations?: { language: string; lineageId: string; versionNumber: number; stage: string | null; status: string; updatedAt: string }[];
};
export type StoryFixtureArticle = {
  id: string; lineageId: string; versionNumber: number; bodyMarkus: string; frontMatter?: string | null;
  links?: { references?: { referenceLineageId: string; title: string | null; role: string; citationKey: string | null }[] };
};
export type StoryFixture = { schema: typeof STORY_FIXTURE_SCHEMA; stories: StoryFixtureRow[]; articles: StoryFixtureArticle[]; announcements?: Record<string, AnnouncementEntry[]> };

type FixtureHolder = { __PAPYRUS_STORY_FIXTURE__?: StoryFixture };

/** The fixture the page carries, or null for the invented sample. */
export function localPreviewStoryFixture(): StoryFixture | null {
  if (!isLocalPreviewEnabled()) return null;
  const fixture = (globalThis as FixtureHolder).__PAPYRUS_STORY_FIXTURE__;
  return fixture?.schema === STORY_FIXTURE_SCHEMA && Array.isArray(fixture.stories) ? fixture : null;
}

/** The inline script that puts the fixture on the page. `<` is escaped so Story text cannot end the script. */
export function storyFixtureScript(json: string): string {
  return `globalThis.__PAPYRUS_STORY_FIXTURE__=${json.replaceAll("<", "\\u003c")};`;
}
