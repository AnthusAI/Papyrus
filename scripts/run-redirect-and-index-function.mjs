// Runs the real CloudFront Function source (amplify/publication/redirect-and-index.js) for one request.
// Input on stdin, JSON: {flags: {storyAddressId, negotiateMarkdown, directoryTwins}, rules, store: {key: target}, uri, accept}.
// Output on stdout, JSON: the function's response (a redirect, or the request with its rewritten uri).
// The behave steps (features_backend/steps/edge_id_routes_steps.py) use it so a scenario goes through the function a site runs.
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const input = JSON.parse(fs.readFileSync(0, "utf8"));
let source = fs.readFileSync(path.join(here, "../amplify/publication/redirect-and-index.js"), "utf8");
for (const [flag, on] of [
  ["PAPYRUS_STORY_ADDRESS_ID", input.flags?.storyAddressId],
  ["PAPYRUS_NEGOTIATE_MARKDOWN", input.flags?.negotiateMarkdown],
  ["PAPYRUS_DIRECTORY_TWINS", input.flags?.directoryTwins],
]) {
  if (on) source = source.replace(`/*${flag}*/false/*END_${flag}*/`, `/*${flag}*/true/*END_${flag}*/`);
}
if ((input.rules ?? []).length > 0) {
  source = source.replace("/*PAPYRUS_PATTERN_RULES*/[]/*END_PAPYRUS_PATTERN_RULES*/", `/*PAPYRUS_PATTERN_RULES*/${JSON.stringify(input.rules)}/*END_PAPYRUS_PATTERN_RULES*/`);
}
const executable = source.replace(/^import cf from "cloudfront";\n/m, "").replace(/^import crypto from "crypto";\n/m, "");
// The store is keyed exactly as the writer keys it: the keys arrive already hashed when they were long.
const store = input.store ?? {};
const fakeCloudFront = {
  kvs: () => ({
    get: async (key) => {
      if (!(key in store)) throw new Error("KeyNotFound");
      return store[key];
    },
  }),
};
const handler = new Function("cf", "crypto", `${executable}\nreturn handler;`)(fakeCloudFront, crypto);
const headers = input.accept ? { accept: { value: input.accept } } : {};
const response = await handler({ request: { uri: input.uri, headers, querystring: {} } });
process.stdout.write(JSON.stringify(response));
