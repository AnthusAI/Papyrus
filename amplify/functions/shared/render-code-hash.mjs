// The hash of the code a Papyrus release renders with: the content-actions handler, the Python modules it bundles and its requirements.
// One implementation for every reader: the release staging writes it into the npm package (amplify/functions/content-actions/render-code-hash.json),
// the package verification recomputes it from the checkout, and the render fingerprint of a checkout computes it directly. Plain ESM with no imports
// of its own, so it runs under node (staging, verification) and under tsx (the backend definition).
import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";

export const RENDER_CODE_HASH_FILE = "render-code-hash.json";
export const CONTENT_ACTIONS_RENDER_INPUTS = { functionDir: "content-actions", modules: ["papyrus_content", "papyrus_knowledge_query"] };

function isBytecode(file) {
  return file.split(path.sep).includes("__pycache__") || file.endsWith(".pyc");
}

function filesUnder(root) {
  if (fs.statSync(root).isFile()) return [root];
  return fs.readdirSync(root).sort().flatMap((entry) => filesUnder(path.join(root, entry))).filter((file) => !isBytecode(file));
}

/** The hex digest of the render code under a Papyrus checkout `root`: file names and bytes, in a fixed order. */
export function renderCodeHash(root, inputs = CONTENT_ACTIONS_RENDER_INPUTS) {
  const hash = createHash("sha256");
  const parts = [
    path.join(root, "amplify/functions", inputs.functionDir, "handler.py"),
    path.join(root, "amplify/functions", inputs.functionDir, "requirements.txt"),
    ...inputs.modules.map((name) => path.join(root, "src", name)),
  ];
  for (const part of parts) {
    hash.update(`${path.relative(root, part)}\0`);
    if (!fs.existsSync(part)) continue;
    for (const file of filesUnder(part)) {
      hash.update(`${path.relative(part, file)}\0`);
      hash.update(fs.readFileSync(file));
    }
  }
  return hash.digest("hex");
}

/** The file the npm package ships: where it goes under a package root, and what it holds. */
export function renderCodeHashPath(root, functionDir = CONTENT_ACTIONS_RENDER_INPUTS.functionDir) {
  return path.join(root, "amplify/functions", functionDir, RENDER_CODE_HASH_FILE);
}

export function renderCodeHashDocument(root, inputs = CONTENT_ACTIONS_RENDER_INPUTS) {
  return `${JSON.stringify({ hash: renderCodeHash(root, inputs), inputs: ["handler.py", "requirements.txt", ...inputs.modules.map((name) => `src/${name}`)] }, null, 2)}\n`;
}
