// The console's "Copy preview link" (features/newsroom-story-address.feature) asks the Stories operation table's `preview_link`, the operation `papyrus stories preview link` runs.
import assert from "node:assert/strict";
import test from "node:test";
import { ContentActionFailure, createContentActionsClient, type ContentActionsTransport } from "../lib/content-actions-client";

function clientAnswering(answer: unknown) {
  const sent: unknown[] = [];
  const transport = { mutations: { storyCommand: async ({ input }: { input: string }) => { sent.push(JSON.parse(input)); return { data: JSON.stringify(answer) }; } } } as unknown as ContentActionsTransport;
  return { client: createContentActionsClient(transport), sent };
}

test("it asks for one Story's link and passes the site's answer on", async () => {
  const answer = { ok: true, lineageId: "story-1", state: "unavailable", url: null, note: "This site addresses Stories by slug, which has no stable address for a draft, so there is no public preview." };
  const { client, sent } = clientAnswering(answer);
  assert.deepEqual(await client.storyPreviewLink("story-1"), answer);
  assert.deepEqual(sent, [{ operation: "preview_link", arguments: { lineageId: "story-1" } }]);
});

test("a refusal is the site's own words", async () => {
  const { client } = clientAnswering({ ok: false, errors: [{ code: "unavailable", message: "This site does not make preview links." }] });
  await assert.rejects(client.storyPreviewLink("story-1"), (error: unknown) => error instanceof ContentActionFailure && /does not make preview links/.test(error.message));
});
