// The hash of the code the post-deploy render runs: the part of the content-actions handler that serves the render, the Python modules that part can reach
// by import (its import closure, found by reading the source at the time the hash is computed, so no list of modules is kept by hand) and the function's requirements.
// One implementation for every reader: the release staging writes it into the npm package (amplify/functions/content-actions/render-code-hash.json),
// the package verification recomputes it from the checkout, and the render fingerprint of a checkout computes it directly. Plain ESM with no imports
// of its own beyond node's, so it runs under node (staging, verification) and under tsx (the backend definition).
//
// A change to a module outside the closure (a command-line command, an agent, a reader page the render never builds) leaves the hash as it was, so a release that
// only touches those does not render the site again.
//
// The closure follows the imports the source states:
// - every import that runs when a module loads (also under `if`, `try` and `class`), without limit;
// - every import inside a function, for LAZY_IMPORT_DEPTH hops: a module reached by a function-level import joins the closure with its load-time imports, and
//   the function-level imports of those are not followed again. Following them without limit reaches almost every module of the package (a publish path
//   imports a checklist, which imports the command line, ...) and would make the hash as wide as the directory it replaces. The depth is the one place this
//   errs toward fewer renders, and `render_code_closure_test.py` (the import-time trace) is what keeps the load-time part honest.
// - the package `__init__` of every module, because importing a module runs it;
// - the data files a closure module reads next to itself (a module that uses `__file__`): the sibling files it names and the data directories it points
//   `__file__` at (the standard front end's `assets`, the citation style).
import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";

export const RENDER_CODE_HASH_FILE = "render-code-hash.json";
export const CONTENT_ACTIONS_RENDER_INPUTS = { functionDir: "content-actions", modules: ["papyrus_content", "papyrus_knowledge_query"] };

/** How many function-level import hops the closure follows (see above). */
export const LAZY_IMPORT_DEPTH = 1;

/**
 * Where the render starts. The handler's own code that serves the deploy render (the functions below and what they call in the handler) is hashed, and the modules
 * the handler imports for it are the closure's roots; so are the render's entry module and the standard projector, which the engine loads by a function-level import.
 */
export const RENDER_ENTRY_POINTS = {
  handlerFunctions: ["run_deploy_render", "authoring_client"],
  modules: ["papyrus_content.projection.deploy_render", "papyrus_content.projection.standard.projector"],
};

function isBytecode(file) {
  return file.split(path.sep).includes("__pycache__") || file.endsWith(".pyc");
}

// ---- reading Python source -------------------------------------------------------------------------------------------------------------------------

/** For each line, whether it sits inside a `def` (an import there runs when the function is called, not when the module loads). */
function linesInsideFunctions(lines) {
  const inside = [];
  const defIndents = [];
  let inString = null;
  for (const line of lines) {
    const trimmed = line.trim();
    const indent = line.length - line.trimStart().length;
    if (inString === null && trimmed !== "" && !/^[#)\]}]/.test(trimmed)) {
      while (defIndents.length > 0 && indent <= defIndents[defIndents.length - 1]) defIndents.pop();
      if (/^(async\s+)?def\s/.test(trimmed)) defIndents.push(indent);
    }
    inside.push(defIndents.length > 0);
    for (const quote of ['"""', "'''"]) {
      const count = line.split(quote).length - 1;
      if (count % 2 === 1) inString = inString === null ? quote : inString === quote ? null : inString;
    }
  }
  return inside;
}

function lineOf(text, offset) {
  let line = 0;
  for (let index = text.indexOf("\n"); index !== -1 && index < offset; index = text.indexOf("\n", index + 1)) line += 1;
  return line;
}

/** The module names a source imports, each with whether the import is inside a function. `module` is a dotted name; `from a import b` yields `a` and `a.b`. */
export function parseImports(text, moduleName, isPackage) {
  const lines = text.split("\n");
  const inside = linesInsideFunctions(lines);
  const packageName = isPackage ? moduleName : moduleName.split(".").slice(0, -1).join(".");
  const found = [];
  const add = (target, lazy) => {
    if (target !== "") found.push({ module: target, lazy });
  };
  for (const match of text.matchAll(/^[ \t]*from[ \t]+(\.*)([\w.]*)[ \t]+import[ \t]+(\([^)]*\)|(?:[^\n\\]|\\\n)*)/gm)) {
    const lazy = inside[lineOf(text, match.index)] === true;
    let base = match[2];
    if (match[1] !== "") {
      const parts = packageName === "" ? [] : packageName.split(".");
      const kept = parts.slice(0, Math.max(0, parts.length - (match[1].length - 1)));
      base = [...kept, ...(match[2] === "" ? [] : [match[2]])].join(".");
    }
    add(base, lazy);
    const names = match[3].replace(/[()\\]/g, " ").split("\n").map((line) => line.replace(/#.*/, "")).join(",").split(",");
    for (const entry of names) {
      const name = entry.trim().split(/\s+as\s+/)[0].trim();
      if (/^\w+$/.test(name)) add(base === "" ? name : `${base}.${name}`, lazy);
    }
  }
  for (const match of text.matchAll(/^[ \t]*import[ \t]+([^\n#;]+)/gm)) {
    const lazy = inside[lineOf(text, match.index)] === true;
    for (const entry of match[1].split(",")) {
      const name = entry.trim().split(/\s+as\s+/)[0].trim();
      if (/^[\w.]+$/.test(name)) add(name, lazy);
    }
  }
  for (const match of text.matchAll(/(?:import_module|__import__)\(\s*["']([\w.]+)["']/g)) add(match[1], inside[lineOf(text, match.index)] === true);
  return found;
}

/** The source file of a dotted module name under `<root>/src`, or undefined (a standard library or third-party module). */
function moduleFile(root, name) {
  if (!/^\w+(\.\w+)*$/.test(name)) return undefined;
  const base = path.join(root, "src", ...name.split("."));
  if (fs.existsSync(path.join(base, "__init__.py"))) return path.join(base, "__init__.py");
  if (fs.existsSync(`${base}.py`)) return `${base}.py`;
  return undefined;
}

// ---- the handler's render path ---------------------------------------------------------------------------------------------------------------------

/** How many steps of the handler's own call graph the render path follows from its entry functions. */
const HANDLER_REFERENCE_DEPTH = 2;

function topLevelBlocks(text) {
  const blocks = [];
  let current;
  let inString = null;
  for (const line of text.split("\n")) {
    const startsBlock = inString === null && line !== "" && !/^[\s#)\]}]/.test(line) && !/^(else|elif|except|finally)\b/.test(line);
    if (startsBlock || current === undefined) {
      current = { lines: [] };
      blocks.push(current);
    }
    current.lines.push(line);
    for (const quote of ['"""', "'''"]) {
      const count = line.split(quote).length - 1;
      if (count % 2 === 1) inString = inString === null ? quote : inString === quote ? null : inString;
    }
  }
  return blocks.map((block) => ({ text: block.lines.join("\n") }));
}

/** The names a top-level `from a import b as c` statement binds, each with the modules it brings in (`a`, and `a.b` when `b` is a module). */
function importedNames(text) {
  const bound = [];
  for (const match of text.matchAll(/^from[ \t]+([\w.]+)[ \t]+import[ \t]+(\([^)]*\)|(?:[^\n\\]|\\\n)*)/gm)) {
    for (const entry of match[2].replace(/[()\\]/g, " ").split("\n").map((line) => line.replace(/#.*/, "")).join(",").split(",")) {
      const [name, alias] = entry.trim().split(/\s+as\s+/);
      if (/^\w+$/.test(name ?? "")) bound.push({ name: alias ?? name, modules: [match[1], `${match[1]}.${name}`] });
    }
  }
  for (const match of text.matchAll(/^import[ \t]+([\w.]+)(?:[ \t]+as[ \t]+(\w+))?/gm)) bound.push({ name: match[2] ?? match[1].split(".")[0], modules: [match[1]] });
  return bound;
}

function definedNames(block) {
  const first = block.text.split("\n")[0];
  const definition = /^(?:async\s+)?def\s+(\w+)|^class\s+(\w+)|^(\w+)\s*(?::[^=\n]+)?=[^=]/.exec(first);
  if (definition) return [definition[1] ?? definition[2] ?? definition[3]];
  if (/^(from|import)\s/.test(first)) return importedNames(block.text).map((entry) => entry.name);
  return [];
}

/**
 * What of the handler serves the deploy render: the top-level code that runs when the module loads (statements that are not definitions) and the entry
 * functions with every top-level definition they name, transitively. Its text goes into the hash, and the modules it imports are the closure's roots.
 */
export function handlerRenderPath(text, entryFunctions = RENDER_ENTRY_POINTS.handlerFunctions) {
  const blocks = topLevelBlocks(text).map((block) => ({ ...block, names: definedNames(block), isImport: /^(from|import)\s/.test(block.text) }));
  const byName = new Map();
  for (const block of blocks) for (const name of block.names) byName.set(name, [...(byName.get(name) ?? []), block]);
  const chosen = new Set();
  const take = (block) => chosen.add(block);
  const codeOf = (block) => block.text.replace(/("""|\'\'\')[\s\S]*?\1/g, " ").replace(/#.*/g, " ");
  const namedBy = (block) => [...new Set(codeOf(block).match(/[A-Za-z_]\w*/g) ?? [])].flatMap((identifier) => (byName.get(identifier) ?? []).filter((named) => !named.isImport));
  for (const block of blocks) {
    const first = block.text.split("\n")[0];
    const runsOnLoad = block.names.length === 0 && !block.isImport && first.trim() !== "" && !first.startsWith("#") && !/^(\"\"\"|\'\'\')/.test(first) && !/^from __future__/.test(first);
    if (runsOnLoad) take(block);
  }
  // The entry functions, the definitions they name (two steps: the handler's call graph reaches every task, and the modules these tasks use are in the closure
  // by the imports of the definitions chosen here), and the imports of everything chosen.
  let frontier = entryFunctions.flatMap((name) => byName.get(name) ?? []);
  for (let step = 0; step <= HANDLER_REFERENCE_DEPTH; step += 1) {
    const next = [];
    for (const block of frontier) {
      if (chosen.has(block) && step > 0) continue;
      take(block);
      next.push(...namedBy(block));
    }
    frontier = next;
  }
  // The modules the chosen code uses: those it imports itself (inside a function), and those of the imported names it mentions.
  const modules = new Set();
  const importedBy = new Map(blocks.filter((block) => block.isImport).flatMap((block) => importedNames(block.text).map((entry) => [entry.name, entry.modules])));
  for (const block of chosen) {
    if (block.isImport) continue;
    for (const entry of parseImports(block.text, "handler", false)) modules.add(entry.module);
    for (const identifier of new Set(codeOf(block).match(/[A-Za-z_]\w*/g) ?? [])) for (const name of importedBy.get(identifier) ?? []) modules.add(name);
  }
  const ordered = blocks.filter((block) => chosen.has(block) && !block.isImport);
  return { text: ordered.map((block) => block.text).join("\n"), modules: [...modules].sort(), functions: ordered.flatMap((block) => block.names) };
}

// ---- the closure -------------------------------------------------------------------------------------------------------------------------------------

/**
 * The data files a module reads relative to itself: a module that uses `__file__` names a sibling file somewhere in its source and a data directory on the
 * line that uses `__file__` (`Path(__file__).parent / "assets"`). A directory counts only when it holds no Python, so a package is never taken for data.
 */
function dataFilesOf(file) {
  const source = fs.readFileSync(file, "utf8");
  if (!source.includes("__file__")) return [];
  const fileLines = source.split("\n").filter((line) => line.includes("__file__")).join("\n");
  const directory = path.dirname(file);
  const found = [];
  const quoted = (text, name) => new RegExp(`["'/]${name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}["']`).test(text);
  const hasPython = (dir) => fs.readdirSync(dir, { withFileTypes: true }).some((entry) => (entry.isDirectory() ? hasPython(path.join(dir, entry.name)) : entry.name.endsWith(".py")));
  const collect = (dir) => {
    for (const entry of fs.readdirSync(dir, { withFileTypes: true }).sort((a, b) => (a.name < b.name ? -1 : 1))) {
      const full = path.join(dir, entry.name);
      if (entry.isDirectory()) collect(full);
      else if (!entry.name.endsWith(".py") && !isBytecode(full)) found.push(full);
    }
  };
  for (const entry of fs.readdirSync(directory, { withFileTypes: true })) {
    const full = path.join(directory, entry.name);
    if (entry.isFile() && !entry.name.endsWith(".py") && !isBytecode(full) && quoted(source, entry.name)) found.push(full);
    else if (entry.isDirectory() && entry.name !== "__pycache__" && quoted(fileLines, entry.name) && !hasPython(full)) collect(full);
  }
  return found;
}

/** The Python modules (dotted names, sorted) and data files the render can reach from `roots`, as relative paths under `root`. */
export function importClosure(root, roots, lazyDepth = LAZY_IMPORT_DEPTH) {
  const depthOf = new Map();
  const queue = [];
  const reach = (name, depth) => {
    if (depth > lazyDepth || !moduleFile(root, name)) return;
    if (!depthOf.has(name) || depthOf.get(name) > depth) {
      depthOf.set(name, depth);
      queue.push(name);
    }
  };
  for (const name of roots) reach(name, 0);
  while (queue.length > 0) {
    const name = queue.shift();
    const file = moduleFile(root, name);
    const depth = depthOf.get(name);
    const parts = name.split(".");
    for (let length = 1; length < parts.length; length += 1) reach(parts.slice(0, length).join("."), depth);
    for (const entry of parseImports(fs.readFileSync(file, "utf8"), name, file.endsWith("__init__.py"))) reach(entry.module, depth + (entry.lazy ? 1 : 0));
  }
  const modules = [...depthOf.keys()].sort();
  const data = new Set();
  for (const name of modules) for (const file of dataFilesOf(moduleFile(root, name))) data.add(path.relative(root, file));
  return { modules, files: [...modules.map((name) => path.relative(root, moduleFile(root, name))), ...data].sort() };
}

/** What the render's hash is made of under a Papyrus checkout `root`: the handler's render path, the closure's files and the requirements. */
export function renderCodeInputs(root, inputs = CONTENT_ACTIONS_RENDER_INPUTS) {
  const handlerFile = path.join(root, "amplify/functions", inputs.functionDir, "handler.py");
  const handler = fs.existsSync(handlerFile) ? handlerRenderPath(fs.readFileSync(handlerFile, "utf8")) : { text: "", modules: [], functions: [] };
  const roots = [...handler.modules, ...RENDER_ENTRY_POINTS.modules].filter((name) => inputs.modules.includes(name.split(".")[0]));
  const closure = importClosure(root, roots);
  return {
    handlerText: handler.text,
    handlerFunctions: handler.functions,
    requirementsFile: path.join("amplify/functions", inputs.functionDir, "requirements.txt"),
    modules: closure.modules,
    files: closure.files,
  };
}

/** The hex digest of the render code under a Papyrus checkout `root`: the handler's render path, then file names and bytes of the closure, in a fixed order. */
export function renderCodeHash(root, inputs = CONTENT_ACTIONS_RENDER_INPUTS) {
  const found = renderCodeInputs(root, inputs);
  const hash = createHash("sha256");
  hash.update(`handler.py\0${found.handlerText}\0`);
  hash.update(`${found.requirementsFile}\0`);
  const requirements = path.join(root, found.requirementsFile);
  if (fs.existsSync(requirements)) hash.update(fs.readFileSync(requirements));
  for (const file of found.files) {
    hash.update(`${file}\0`);
    hash.update(fs.readFileSync(path.join(root, file)));
  }
  return hash.digest("hex");
}

/** The file the npm package ships: where it goes under a package root, and what it holds. */
export function renderCodeHashPath(root, functionDir = CONTENT_ACTIONS_RENDER_INPUTS.functionDir) {
  return path.join(root, "amplify/functions", functionDir, RENDER_CODE_HASH_FILE);
}

export function renderCodeHashDocument(root, inputs = CONTENT_ACTIONS_RENDER_INPUTS) {
  const found = renderCodeInputs(root, inputs);
  return `${JSON.stringify({ hash: renderCodeHash(root, inputs), inputs: ["handler.py (the deploy render's functions)", "requirements.txt", `the import closure of the render: ${found.modules.length} modules`] }, null, 2)}\n`;
}
