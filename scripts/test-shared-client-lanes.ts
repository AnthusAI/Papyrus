import assert from "node:assert/strict";
import { classifyCurationCaller } from "../amplify/functions/shared/curation-caller";
import { editOriginOf } from "../amplify/functions/shared/edit-origin";
import { verifiedStoryActor } from "../amplify/functions/category-action/story-rating-activity";

// A site whose web, CLI and console share one sign-in client (Anthus): no CLI client is configured, so every user-pool token is an unseparated session.
const shared = { web: "web", cli: null, mcp: "mcp" };
const editor = { sub: "person", "cognito:groups": ["editor"] };
const caller = classifyCurationCaller({ claims: { ...editor, token_use: "id", aud: "web" } }, shared);
assert.equal(caller.lane, "unseparated-session");
assert.equal(editOriginOf(caller), "signed-in");
assert.equal(editOriginOf(classifyCurationCaller({ claims: { ...editor, token_use: "id", aud: "web" } }, { ...shared, cli: "cli" })), "newsroom");

// The console declares nothing: on a shared client that is the person, as in the Newsroom lane.
assert.equal(verifiedStoryActor(caller, undefined).actorKind, "person");
assert.equal(verifiedStoryActor(caller, { actorKind: "person" }).actorKind, "person");
const agent = { actorKind: "agent", executionMode: "interactive", agentVendor: "Anthropic", agentProduct: "Claude Code", modelName: "claude-opus-5-5", modelVersionStatus: "unavailable" };
assert.equal(verifiedStoryActor(caller, agent).actorKind, "agent");
// Still refused: a CLI session declares nothing, and an MCP session cannot be a person.
const cliCaller = classifyCurationCaller({ claims: { ...editor, token_use: "id", aud: "cli" } }, { ...shared, cli: "cli" });
assert.throws(() => verifiedStoryActor(cliCaller, undefined));
assert.throws(() => verifiedStoryActor(classifyCurationCaller({ claims: { ...editor, token_use: "id", aud: "mcp" } }, shared), { actorKind: "person" }));
console.log("shared-client lanes: ok");
