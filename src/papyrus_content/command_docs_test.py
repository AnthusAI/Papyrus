"""The command regions of the docs are generated from the registry (scripts/generate_command_docs.py), and the provenance text has one home."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _generator():
    spec = importlib.util.spec_from_file_location("generate_command_docs", ROOT / "scripts" / "generate_command_docs.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_every_generated_region_matches_the_registry(capsys):
    assert _generator().main(["--check"]) == 0, capsys.readouterr().out


def test_a_region_that_differs_from_the_registry_is_reported():
    generator = _generator()
    text = "<!-- generated:commands:x -->\nold\n<!-- /generated:commands:x -->"
    updated, stale = generator.rewrite(text, {"x": "new"})
    assert stale == ["x"] and "new" in updated and "old" not in updated
    assert generator.rewrite(updated, {"x": "new"})[1] == []
    assert generator.rewrite("no markers", {"x": "new"})[1] == ["x (no markers)"]


def test_every_verb_of_the_grammar_is_in_a_generated_region():
    from .command_registry import GRAMMAR

    text = (ROOT / "docs" / "operator-cli.md").read_text()
    assert [verb.words for verb in GRAMMAR if f"`papyrus {verb.words}" not in text] == []


def test_the_provenance_declaration_is_written_in_one_file():
    needle = "modelVersionStatus"
    holders = sorted(path.relative_to(ROOT).as_posix() for pattern in ("docs/*.md", "src/papyrus_content/data/**/*.md") for path in ROOT.glob(pattern) if needle in path.read_text())
    assert holders == ["src/papyrus_content/data/guides/provenance.md"]


def _provenance_guide_blocks():
    """The indented example blocks of the provenance guide, each as text."""
    blocks, current = [], []
    for line in (ROOT / "src" / "papyrus_content" / "data" / "guides" / "provenance.md").read_text().splitlines():
        if line.startswith("    "):
            current.append(line[4:])
        elif current and line.strip():
            blocks, current = blocks + ["\n".join(current)], []
        elif not current:
            continue
    return blocks + (["\n".join(current)] if current else [])


def test_every_documented_client_header_passes_the_provenance_validator():
    import json
    import re
    import tomllib

    from papyrus_content.story_provenance import declaration

    blocks = _provenance_guide_blocks()
    headers = {}
    for block in blocks:
        if block.startswith("{\n") and "mcpServers" in block:
            headers["antigravity"] = json.loads(block)["mcpServers"]["papyrus-shipped"]["headers"]["X-Papyrus-Provenance"]
        elif block.startswith("[mcp_servers."):
            headers["codex"] = tomllib.loads(block)["mcp_servers"]["papyrus-shipped"]["http_headers"]["X-Papyrus-Provenance"]
        elif block.startswith("claude mcp add"):
            headers["claude-code"] = re.search(r"--header 'X-Papyrus-Provenance: (.*)'$", block).group(1)
        elif block.startswith('{"actorKind":"agent"'):
            headers.setdefault("per-call", block)
    assert sorted(headers) == ["antigravity", "claude-code", "codex", "per-call"]
    for name, value in headers.items():
        parsed = declaration(json.loads(value), agent_only=True)
        assert parsed["actorKind"] == "agent" and parsed["modelName"], name
