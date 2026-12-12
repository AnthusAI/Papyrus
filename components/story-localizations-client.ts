import { generateClient } from "aws-amplify/data";
import type { Schema } from "../amplify/data/resource";
import { isLocalPreviewEnabled } from "../lib/local-preview";
import { createLocalPreviewLocalizationRows } from "../lib/local-preview-seed";
import { readLocalizations, summarizeLocalizations, type LocalizationRow, type StoryLocalization } from "../lib/story-localizations";
import { configureAmplifyClient } from "./amplify-client-provider";

/** The localizations of each given language group, in batched reads of the language-group index (lib/story-localizations.ts); a group with none maps to an empty list. */
export async function loadStoryLocalizations(groups: readonly string[]): Promise<Map<string, StoryLocalization[]>> {
  if (isLocalPreviewEnabled()) return new Map(groups.map(group => [group, summarizeLocalizations(createLocalPreviewLocalizationRows(group) as LocalizationRow[])]));
  configureAmplifyClient();
  const client = generateClient<Schema>() as unknown as {
    graphql: (options: Record<string, unknown>) => Promise<{ data?: Record<string, never> | null; errors?: { message?: string }[] | null }>;
  };
  return readLocalizations(async ({ query, variables }) => {
    const response = await client.graphql({ query, variables, authMode: "userPool" });
    if (response.errors?.length) throw new Error(response.errors.map(error => error.message ?? "GraphQL error").join("; "));
    return (response.data ?? {}) as never;
  }, groups);
}
