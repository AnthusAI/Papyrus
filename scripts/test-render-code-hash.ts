// The render-code hash covers the definitions the post-deploy render can run and nothing else: run with `tsx --test scripts/test-render-code-hash.ts`.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import { renderCodeHash, renderCodeInputs } from "../amplify/functions/shared/render-code-hash.mjs";

const HANDLER = `from __future__ import annotations

from papyrus_content.projection.deploy_render import deploy_render
from papyrus_content.story_schedule import schedule

LOG_NAME = "handler"
REFERENCE_PREVIEW_TASK = "reference-preview"


def authoring_client():
    return None


def run_deploy_render(client):
    return run_deploy_render_task(client)


def run_deploy_render_task(client):
    return deploy_render(client)


def schedule_action(arguments):
    return schedule(arguments)


def run_reference_preview_task(client, task):
    return REFERENCE_PREVIEW_TASK
`;

const FILES: Record<string, string> = {
  "amplify/functions/content-actions/handler.py": HANDLER,
  "amplify/functions/content-actions/requirements.txt": "PyYAML\n",
  "src/papyrus_content/__init__.py": "",
  "src/papyrus_content/projection/__init__.py": "",
  "src/papyrus_content/projection/deploy_render.py": "from .engine import project_all\n\n\ndef deploy_render(client):\n    return project_all(client)\n",
  "src/papyrus_content/projection/engine.py":
    "from ..markus import render\n\n\ndef project_all(client):\n    from ..lazy_one import helper\n    return render(helper(client))\n\n\ndef engine_only_for_other_callers():\n    return 0\n",
  "src/papyrus_content/projection/standard/__init__.py": "",
  "src/papyrus_content/projection/standard/projector.py": "ASSETS = Path(__file__).parent / 'assets'\n\n\nclass Projector:\n    def item_pages(self):\n        return self.helper()\n\n    def helper(self):\n        return 1\n\n    def unused(self):\n        return 2\n",
  "src/papyrus_content/projection/standard/assets/site.css": "body {}\n",
  "src/papyrus_content/markus.py":
    'TITLE = "t"\nUNUSED = 2\n\n\ndef render(value):\n    """Draw it."""\n    return value  # as is\n\n\ndef never_called():\n    return 1\n\n\nclass Writer:\n    def put(self):\n        return 1\n\n    def delete(self):\n        return 2\n',
  "src/papyrus_content/lazy_one.py": "def helper(value):\n    from .lazy_two import deeper\n    return deeper(value)\n",
  "src/papyrus_content/lazy_two.py": "def deeper(value):\n    from .lazy_three import deepest\n    return deepest(value)\n",
  "src/papyrus_content/lazy_three.py": "def deepest(value):\n    return value\n",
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
    return renderCodeHash(base) === renderCodeHash(changed) ? "same" : "different";
  } finally {
    fs.rmSync(base, { recursive: true, force: true });
    fs.rmSync(changed, { recursive: true, force: true });
  }
}

const MARKUS = FILES["src/papyrus_content/markus.py"];

test("a change to a function the render never names leaves the hash as it was, even in a module the render loads", () => {
  assert.equal(hashAfter({ "src/papyrus_content/markus.py": MARKUS.replace("def never_called():\n    return 1", "def never_called():\n    return 99") }), "same");
  assert.equal(hashAfter({ "src/papyrus_content/markus.py": MARKUS.replace("UNUSED = 2", "UNUSED = 3") }), "same");
  assert.equal(hashAfter({ "src/papyrus_content/markus.py": `${MARKUS}\n\ndef added_later():\n    return 4\n` }), "same");
  assert.equal(hashAfter({ "src/papyrus_content/projection/engine.py": FILES["src/papyrus_content/projection/engine.py"].replace("return 0", "return 5") }), "same");
  assert.equal(hashAfter({ "src/papyrus_content/new_command.py": "X = 1\n" }), "same");
});

test("a change to a definition the render names changes the hash", () => {
  assert.equal(hashAfter({ "src/papyrus_content/markus.py": MARKUS.replace("return value  # as is", "return value + 1") }), "different");
  assert.equal(hashAfter({ "src/papyrus_content/projection/deploy_render.py": FILES["src/papyrus_content/projection/deploy_render.py"].replace("project_all(client)", "project_all(client, 1)") }), "different");
});

test("a comment, a docstring or a reformat leaves the hash as it was", () => {
  assert.equal(hashAfter({ "src/papyrus_content/markus.py": MARKUS.replace("Draw it.", "Draw the value.").replace("  # as is", "  # unchanged").replace("return value", "return  value") }), "same");
});

test("a definition reached by a chain of function-level imports is covered, however long the chain", () => {
  assert.equal(hashAfter({ "src/papyrus_content/lazy_one.py": "def helper(value):\n    from .lazy_two import deeper\n    return deeper(value) or 1\n" }), "different");
  assert.equal(hashAfter({ "src/papyrus_content/lazy_three.py": "def deepest(value):\n    return 3\n" }), "different");
});

test("a method is covered when its name is used and not when nothing names it", () => {
  const projector = FILES["src/papyrus_content/projection/standard/projector.py"];
  assert.equal(hashAfter({ "src/papyrus_content/projection/standard/projector.py": projector.replace("return 1\n\n    def unused", "return 11\n\n    def unused") }), "different", "the entry module is hashed whole");
  const markusUsing = { "src/papyrus_content/markus.py": MARKUS, "src/papyrus_content/projection/engine.py": FILES["src/papyrus_content/projection/engine.py"].replace("return render(helper(client))", "return Writer().put() or render(helper(client))").replace("import render", "import Writer, render") };
  const base = { ...markusUsing };
  const putChanged = { ...markusUsing, "src/papyrus_content/markus.py": MARKUS.replace("def put(self):\n        return 1", "def put(self):\n        return 9") };
  const deleteChanged = { ...markusUsing, "src/papyrus_content/markus.py": MARKUS.replace("def delete(self):\n        return 2", "def delete(self):\n        return 9") };
  const compare = (a: Record<string, string | null>, b: Record<string, string | null>) => {
    const left = checkout(a);
    const right = checkout(b);
    try {
      return renderCodeHash(left) === renderCodeHash(right) ? "same" : "different";
    } finally {
      fs.rmSync(left, { recursive: true, force: true });
      fs.rmSync(right, { recursive: true, force: true });
    }
  };
  assert.equal(compare(base, putChanged), "different", "writer.put() names put");
  assert.equal(compare(base, deleteChanged), "same", "nothing names delete");
});

test("a function with the name of an attribute is not taken for it: only a name the code resolves to it brings it in", () => {
  const withOther = {
    "src/papyrus_content/other.py": "def put():\n    return 1\n",
    "src/papyrus_content/projection/engine.py": FILES["src/papyrus_content/projection/engine.py"].replace("return render(helper(client))", "return render(helper(client)).put()").replace("from ..markus import render", "from ..markus import render\nimport papyrus_content.other"),
  };
  assert.equal(
    (() => {
      const left = checkout(withOther);
      const right = checkout({ ...withOther, "src/papyrus_content/other.py": "def put():\n    return 2\n" });
      try {
        return renderCodeHash(left) === renderCodeHash(right) ? "same" : "different";
      } finally {
        fs.rmSync(left, { recursive: true, force: true });
        fs.rmSync(right, { recursive: true, force: true });
      }
    })(),
    "same",
  );
});

test("the statements that run when a module loads are covered", () => {
  assert.equal(hashAfter({ "src/papyrus_content/markus.py": `register("markus")\n${MARKUS}` }), "different");
  assert.equal(hashAfter({ "src/papyrus_content/projection/__init__.py": "register_projection()\n" }), "different", "a package's own statements run when a module in it is imported");
  assert.equal(hashAfter({ "src/papyrus_content/projection/__init__.py": "from .engine import project_all\n" }), "same", "an import nothing uses by name adds no definition: the module it names is covered by what is used of it");
});

test("a data file a reached module reads next to itself is covered, and a file nothing names is not", () => {
  assert.equal(hashAfter({ "src/papyrus_content/projection/standard/assets/site.css": "body { color: red; }\n" }), "different");
  assert.equal(hashAfter({ "src/papyrus_content/projection/standard/notes.txt": "not read\n" }), "same");
});

test("the handler's deploy render functions are covered; another task's code in the handler is not", () => {
  assert.equal(hashAfter({ "amplify/functions/content-actions/handler.py": HANDLER.replace("return deploy_render(client)", "return deploy_render(client, 1)") }), "different");
  assert.equal(hashAfter({ "amplify/functions/content-actions/handler.py": HANDLER.replace("return schedule(arguments)", "return schedule(arguments, 2)") }), "same");
  assert.equal(hashAfter({ "amplify/functions/content-actions/handler.py": HANDLER.replace('REFERENCE_PREVIEW_TASK = "reference-preview"', 'REFERENCE_PREVIEW_TASK = "preview"') }), "same", "a constant only another task uses");
  assert.equal(hashAfter({ "amplify/functions/content-actions/handler.py": `${HANDLER}\n\ndef schedule_reference_previews(created):\n    return created\n` }), "same", "a new function nothing the render runs calls");
});

test("a module only another handler task imports stays outside; ones the render path imports are inside", () => {
  const root = checkout();
  try {
    const found = renderCodeInputs(root);
    assert.ok(found.modules.includes("papyrus_content.projection.engine"));
    assert.ok(found.modules.includes("papyrus_content.markus"));
    assert.ok(found.modules.includes("papyrus_content.lazy_three"));
    assert.ok(!found.modules.includes("papyrus_content.story_schedule"));
    assert.ok(!found.modules.includes("papyrus_content.cli"));
    assert.ok(!found.modules.includes("papyrus_content.agent_runs"));
    assert.ok(found.units.includes("papyrus_content.markus:render"));
    assert.ok(!found.units.includes("papyrus_content.markus:never_called"));
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test("the requirements file is covered", () => {
  assert.equal(hashAfter({ "amplify/functions/content-actions/requirements.txt": "PyYAML\nPillow\n" }), "different");
});

test("this checkout: the render's definitions are covered and the command line and MCP discovery are not", () => {
  const root = path.resolve(import.meta.dirname, "..");
  const found = renderCodeInputs(root);
  for (const name of ["papyrus_content.projection.deploy_render", "papyrus_content.projection.engine", "papyrus_content.projection.standard.projector", "papyrus_content.markus_renderer.build"]) {
    assert.ok(found.modules.includes(name), `${name} is covered`);
  }
  for (const name of ["papyrus_content.cli", "papyrus_content.command_registry", "papyrus_content.mcp_discovery"]) {
    assert.ok(!found.modules.includes(name), `${name} is not covered`);
  }
  assert.ok(found.files.some((file) => file.includes("projection/standard/assets/papyrus-publication.css")), "the standard front end's assets are covered");
  assert.equal(found.hash, renderCodeHash(root), "the same checkout always hashes the same");
});
