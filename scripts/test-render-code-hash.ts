// The render-code hash covers the import closure of the post-deploy render and nothing else: run with `tsx --test scripts/test-render-code-hash.ts`.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import { handlerRenderPath, importClosure, parseImports, renderCodeHash, renderCodeInputs } from "../amplify/functions/shared/render-code-hash.mjs";

const HANDLER = `from __future__ import annotations

from papyrus_content.projection.deploy_render import deploy_render
from papyrus_content.story_schedule import schedule


def authoring_client():
    return None


def run_deploy_render(client):
    return run_deploy_render_task(client)


def run_deploy_render_task(client):
    return deploy_render(client)


def schedule_action(arguments):
    return schedule(arguments)
`;

const FILES: Record<string, string> = {
  "amplify/functions/content-actions/handler.py": HANDLER,
  "amplify/functions/content-actions/requirements.txt": "PyYAML\n",
  "src/papyrus_content/__init__.py": "",
  "src/papyrus_content/projection/__init__.py": "",
  "src/papyrus_content/projection/deploy_render.py": "from .engine import project_all\n",
  "src/papyrus_content/projection/engine.py": "from ..markus import render\n\ndef project_all():\n    from ..lazy_one import helper\n    return helper\n",
  "src/papyrus_content/projection/standard/__init__.py": "",
  "src/papyrus_content/projection/standard/projector.py": "ASSETS = Path(__file__).parent / 'assets'\n",
  "src/papyrus_content/projection/standard/assets/site.css": "body {}\n",
  "src/papyrus_content/markus.py": "def render():\n    pass\n",
  "src/papyrus_content/lazy_one.py": "def helper():\n    from .lazy_two import deeper\n    return deeper\n",
  "src/papyrus_content/lazy_two.py": "def deeper():\n    from .lazy_three import deepest\n    return deepest\n",
  "src/papyrus_content/lazy_three.py": "def deepest():\n    pass\n",
  "src/papyrus_content/story_schedule.py": "def schedule(arguments):\n    from .cli import run\n    return run\n",
  "src/papyrus_content/cli.py": "def run():\n    pass\n",
  "src/papyrus_content/agent_runs.py": "def run_agent():\n    pass\n",
  "src/papyrus_knowledge_query/__init__.py": "",
};

function checkout(overrides: Record<string, string | null> = {}): string {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "render-code-hash-"));
  for (const [relative, text] of Object.entries({ ...FILES, ...overrides })) {
    if (text === null) continue;
    fs.mkdirSync(path.dirname(path.join(root, relative)), { recursive: true });
    fs.writeFileSync(path.join(root, relative), text);
  }
  return root;
}

function hashAfter(change: Record<string, string | null>): string {
  const base = checkout();
  const changed = checkout(change);
  try {
    const before = renderCodeHash(base);
    const after = renderCodeHash(changed);
    return before === after ? "same" : "different";
  } finally {
    fs.rmSync(base, { recursive: true, force: true });
    fs.rmSync(changed, { recursive: true, force: true });
  }
}

test("a change to a module outside the render's import closure leaves the hash as it was", () => {
  assert.equal(hashAfter({ "src/papyrus_content/agent_runs.py": "def run_agent():\n    return 1\n" }), "same");
  assert.equal(hashAfter({ "src/papyrus_content/new_command.py": "X = 1\n" }), "same");
});

test("a change to a module inside the closure changes the hash", () => {
  assert.equal(hashAfter({ "src/papyrus_content/markus.py": "def render():\n    return 1\n" }), "different");
  assert.equal(hashAfter({ "src/papyrus_content/projection/engine.py": "from ..markus import render\n# changed\n" }), "different");
});

test("a change to a module reached by a function-level import changes the hash, one hop deep and no further", () => {
  assert.equal(hashAfter({ "src/papyrus_content/lazy_one.py": "def helper():\n    return 2\n" }), "different");
  assert.equal(hashAfter({ "src/papyrus_content/lazy_three.py": "def deepest():\n    return 3\n" }), "same");
});

test("a data file a closure module reads next to itself is covered, and a file nothing names is not", () => {
  assert.equal(hashAfter({ "src/papyrus_content/projection/standard/assets/site.css": "body { color: red; }\n" }), "different");
  assert.equal(hashAfter({ "src/papyrus_content/projection/standard/notes.txt": "not read\n" }), "same");
});

test("the handler's code for the deploy render is covered; another task's code in the handler is not", () => {
  assert.equal(hashAfter({ "amplify/functions/content-actions/handler.py": HANDLER.replace("return deploy_render(client)", "return deploy_render(client, 1)") }), "different");
  assert.equal(hashAfter({ "amplify/functions/content-actions/handler.py": HANDLER.replace("return schedule(arguments)", "return schedule(arguments, 2)") }), "same");
});

test("a module only another handler task imports stays outside the closure; one the render path imports is inside", () => {
  const root = checkout();
  try {
    const found = renderCodeInputs(root);
    assert.ok(found.modules.includes("papyrus_content.projection.engine"));
    assert.ok(found.modules.includes("papyrus_content.markus"));
    assert.ok(!found.modules.includes("papyrus_content.story_schedule"));
    assert.ok(!found.modules.includes("papyrus_content.cli"));
    assert.ok(!found.modules.includes("papyrus_content.agent_runs"));
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test("the requirements file is covered", () => {
  assert.equal(hashAfter({ "amplify/functions/content-actions/requirements.txt": "PyYAML\nPillow\n" }), "different");
});

test("the package __init__ of a module in the closure is covered, because importing the module runs it", () => {
  assert.equal(hashAfter({ "src/papyrus_content/projection/__init__.py": "from .engine import project_all\n" }), "different");
});

test("import statements are read in every form the code uses", () => {
  const source = [
    "import os",
    "import a.b as c, d",
    "from .sibling import (",
    "    one,  # comment",
    "    two as second,",
    ")",
    "from .. import uncle",
    "try:",
    "    from .guarded import g",
    "except ImportError:",
    "    pass",
    "",
    "class K:",
    "    from .in_class import k",
    "",
    "def f(",
    "    x,",
    "):",
    "    from .lazy import y",
    "    importlib.import_module('p.q')",
    "",
    "from .after import z",
  ].join("\n");
  const found = parseImports(source, "p.pkg.mod", false);
  const lazy = new Map(found.map((entry) => [entry.module, entry.lazy]));
  assert.equal(lazy.get("a.b"), false);
  assert.equal(lazy.get("p.pkg.sibling"), false);
  assert.equal(lazy.get("p.pkg.sibling.two"), false);
  assert.equal(lazy.get("p.uncle"), false);
  assert.equal(lazy.get("p.pkg.guarded"), false);
  assert.equal(lazy.get("p.pkg.in_class"), false, "a class body runs when the module loads");
  assert.equal(lazy.get("p.pkg.lazy"), true);
  assert.equal(lazy.get("p.q"), true);
  assert.equal(lazy.get("p.pkg.after"), false, "a function's multi-line signature does not leave the rest of the file inside it");
});

test("the handler's render path names the entry functions and what they call, not other tasks", () => {
  const found = handlerRenderPath(HANDLER);
  assert.deepEqual(found.functions.sort(), ["authoring_client", "run_deploy_render", "run_deploy_render_task"].sort());
  assert.ok(found.modules.includes("papyrus_content.projection.deploy_render"));
  assert.ok(!found.modules.includes("papyrus_content.story_schedule"));
});

test("the closure of this checkout holds the render and leaves out the command line", () => {
  const root = path.resolve(import.meta.dirname, "..");
  const found = renderCodeInputs(root);
  for (const name of ["papyrus_content.projection.deploy_render", "papyrus_content.projection.engine", "papyrus_content.projection.standard.projector", "papyrus_content.markus_renderer.build"]) {
    assert.ok(found.modules.includes(name), `${name} is in the closure`);
  }
  for (const name of ["papyrus_content.cli", "papyrus_content.cli_doctor", "papyrus_content.images.operations"]) {
    assert.ok(!found.modules.includes(name), `${name} is not in the closure`);
  }
  assert.ok(found.files.some((file) => file.includes("projection/standard/assets/papyrus-publication.css")), "the standard front end's assets are covered");
  assert.ok(importClosure(root, ["papyrus_content.projection.deploy_render"], 0).modules.length < found.modules.length);
});
