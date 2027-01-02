// The hash of the code the post-deploy render runs: the definitions (functions, classes, methods, constants) of the content-actions handler and of the Python
// modules that the render's entry points can name, and the function's requirements. One implementation for every reader: the release staging writes it into
// the npm package (amplify/functions/content-actions/render-code-hash.json), the package verification recomputes it from the checkout, and the render
// fingerprint of a checkout computes it directly.
//
// The reading of the Python source is `render_code_hash.py` (next to this file, standard library only, run with `python3` or `PAPYRUS_PIP_PYTHON`): it
// resolves the names that included code uses to the definitions they stand for, so a change to a function the render never calls (a command, an agent, a
// message only the command line prints) leaves the hash as it was, even in a module the render loads. A comment, a docstring or a reformat leaves it as it
// was too. `src/papyrus_content/projection/render_code_closure_test.py` runs the render over the fixture sites and fails if it runs a function the hash
// leaves out.
//
// What is hashed, and why: see the header of `render_code_hash.py`. In package mode (a site installing `@anthusai/papyrus`) none of this runs: the hash is
// the file the package ships, computed from the checkout it was staged from.
import { execFileSync } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";

export const RENDER_CODE_HASH_FILE = "render-code-hash.json";
export const CONTENT_ACTIONS_RENDER_INPUTS = { functionDir: "content-actions", modules: ["papyrus_content", "papyrus_knowledge_query"] };

/**
 * Where the render starts: the handler's functions that run it, and the render's entry modules, every definition of which is hashed (the standard projector
 * is loaded by a computed name and called by its protocol, so its code cannot be followed by name).
 */
export const RENDER_ENTRY_POINTS = {
  handlerFunctions: ["run_deploy_render", "authoring_client"],
  modules: ["papyrus_content.projection.deploy_render", "papyrus_content.projection.standard.projector"],
};

const READER = fileURLToPath(new URL("./render_code_hash.py", import.meta.url));

/** What the render's hash is made of under a Papyrus checkout `root`: the hash, the modules reached, the definitions included (`module:name`) and the data files. */
export function renderCodeInputs(root, inputs = CONTENT_ACTIONS_RENDER_INPUTS) {
  const python = (process.env.PAPYRUS_PIP_PYTHON ?? "python3").trim() || "python3";
  const output = execFileSync(python, [READER, path.resolve(root), inputs.functionDir, ...inputs.modules, "--", ...RENDER_ENTRY_POINTS.modules], {
    encoding: "utf8",
    maxBuffer: 256 * 1024 * 1024,
    stdio: ["ignore", "pipe", "inherit"],
  });
  return JSON.parse(output);
}

/** The hex digest of the render code under a Papyrus checkout `root`. */
export function renderCodeHash(root, inputs = CONTENT_ACTIONS_RENDER_INPUTS) {
  return renderCodeInputs(root, inputs).hash;
}

/** The file the npm package ships: where it goes under a package root, and what it holds. */
export function renderCodeHashPath(root, functionDir = CONTENT_ACTIONS_RENDER_INPUTS.functionDir) {
  return path.join(root, "amplify/functions", functionDir, RENDER_CODE_HASH_FILE);
}

export function renderCodeHashDocument(root, inputs = CONTENT_ACTIONS_RENDER_INPUTS) {
  const found = renderCodeInputs(root, inputs);
  return `${JSON.stringify({ hash: found.hash, inputs: ["handler.py (the deploy render's functions)", "requirements.txt", `the definitions the render can name: ${found.units.length} in ${found.modules.length} modules`] }, null, 2)}\n`;
}
