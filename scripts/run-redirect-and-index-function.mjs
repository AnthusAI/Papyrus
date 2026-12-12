// Runs the real CloudFront Function source (amplify/publication/redirect-and-index.js) for one request.
// Input on stdin, JSON: {flags: {negotiateMarkdown, directoryTwins, storyAddressId}, rules, uri, accept}.
// Output on stdout, JSON: the function's response (a redirect, or the request with its rewritten uri).
// The behave steps (features_backend/steps/edge_id_routes_steps.py) use it so a scenario goes through the function a site runs.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const input = JSON.parse(fs.readFileSync(0, "utf8"));
let source = fs.readFileSync(path.join(here, "../amplify/publication/redirect-and-index.js"), "utf8");
for (const [flag, on] of [
  ["PAPYRUS_NEGOTIATE_MARKDOWN", input.flags?.negotiateMarkdown],
  ["PAPYRUS_DIRECTORY_TWINS", input.flags?.directoryTwins],
  ["PAPYRUS_STORY_ADDRESS_ID", input.flags?.storyAddressId],
]) {
  if (on) source = source.replace(`/*${flag}*/false/*END_${flag}*/`, `/*${flag}*/true/*END_${flag}*/`);
}
if ((input.rules ?? []).length > 0) {
  source = source.replace("/*PAPYRUS_PATTERN_RULES*/[]/*END_PAPYRUS_PATTERN_RULES*/", `/*PAPYRUS_PATTERN_RULES*/${JSON.stringify(input.rules)}/*END_PAPYRUS_PATTERN_RULES*/`);
}
const handler = new Function(`${source}\nreturn handler;`)();
const headers = input.accept ? { accept: { value: input.accept } } : {};
const response = handler({ request: { uri: input.uri, headers, querystring: {} } });
process.stdout.write(JSON.stringify(response));
