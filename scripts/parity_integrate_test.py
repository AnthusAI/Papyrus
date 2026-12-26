import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT_PATH = Path(__file__).with_name("parity_integrate.py")
specification = importlib.util.spec_from_file_location("parity_integrate", SCRIPT_PATH)
parity_integrate = importlib.util.module_from_spec(specification)
sys.modules["parity_integrate"] = parity_integrate
specification.loader.exec_module(parity_integrate)

REASON = "Not moved yet: a work item gives it a registered command so a signed-in person can run it."


def entry(category="move"):
    return {"category": category, "reason": REASON, "lane": "cli", "tracked": "PPY-000000"}


def write_ledger(directory: Path, name: str, verbs: dict, **extra) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    body = {"item": name, "verbs": verbs, **extra}
    (directory / f"{name}.json").write_text(json.dumps(body, indent=1) + "\n")


@pytest.fixture
def ledger_directory(tmp_path):
    directory = tmp_path / "cli_only"
    write_ledger(directory, "GW1", {}, **{parity_integrate.CEILING_KEY: 10})
    write_ledger(directory, "A01", {"reviews raise": entry(), "reviews withdraw": entry()})
    write_ledger(directory, "A02", {"assignments release": entry()})
    write_ledger(directory, "L01", {"pods check": entry("local")})
    return directory


def snapshot(directory: Path) -> dict:
    return {path.name: path.read_text() for path in sorted(directory.glob("*.json"))}


def test_a_moved_verb_loses_its_entry_an_empty_file_goes_and_the_ceiling_drops(ledger_directory):
    report = parity_integrate.finish_ledger(ledger_directory, ["reviews raise", "assignments release"])
    assert report.removed_entries == {"A01": ["reviews raise"], "A02": ["assignments release"]}
    assert report.deleted_files == ["A02.json"]
    assert not (ledger_directory / "A02.json").exists()
    assert list(json.loads((ledger_directory / "A01.json").read_text())["verbs"]) == ["reviews withdraw"]
    assert json.loads((ledger_directory / "GW1.json").read_text())[parity_integrate.CEILING_KEY] == 1
    assert report.problems == []


def test_a_second_run_changes_nothing(ledger_directory):
    parity_integrate.finish_ledger(ledger_directory, ["reviews raise"])
    after_first = snapshot(ledger_directory)
    second = parity_integrate.finish_ledger(ledger_directory, ["reviews raise"])
    assert snapshot(ledger_directory) == after_first
    assert not second.changed_anything


def test_a_lasting_entry_for_a_moved_verb_is_a_problem_and_stays(ledger_directory):
    report = parity_integrate.finish_ledger(ledger_directory, ["pods check"])
    assert "pods check" in json.loads((ledger_directory / "L01.json").read_text())["verbs"]
    assert any("lasting category local" in problem for problem in report.problems)


def test_a_file_that_belongs_to_no_known_item_is_a_problem(ledger_directory):
    report = parity_integrate.finish_ledger(ledger_directory, [], known_items={"GW1", "A01", "A02"})
    assert any("L01.json belongs to no work item" in problem for problem in report.problems)


def test_the_ceiling_never_rises(ledger_directory):
    write_ledger(ledger_directory, "GW1", {}, **{parity_integrate.CEILING_KEY: 2})
    report = parity_integrate.finish_ledger(ledger_directory, [])
    assert report.new_ceiling == 2


def test_the_merge_order_follows_dependencies_even_through_an_unrequested_item():
    dependencies = {"A": (), "B": ("A",), "C": ("B",), "D": ()}
    assert parity_integrate.merge_order(["C", "D", "A"], dependencies) == ["D", "A", "C"]
    assert parity_integrate.merge_order(["C", "B", "A"], dependencies) == ["A", "B", "C"]


def test_a_dependency_loop_is_refused():
    with pytest.raises(parity_integrate.IntegrationError):
        parity_integrate.merge_order(["A", "B"], {"A": ("B",), "B": ("A",)})


def test_file_conflicts_list_only_shared_files():
    conflicts = parity_integrate.file_conflicts({"A": frozenset({"x", "y"}), "B": frozenset({"y", "z"}), "C": frozenset({"w"})})
    assert conflicts == {"y": ["A", "B"]}


def git(root, *arguments):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.test", *arguments], cwd=root, check=True, capture_output=True)


@pytest.fixture
def repository_with_branches(tmp_path):
    root = tmp_path / "repository"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    (root / "base.txt").write_text("base\n")
    git(root, "add", "."), git(root, "commit", "-q", "-m", "base")
    for name, filename in (("a1", "one.txt"), ("a2", "two.txt"), ("a3", "one.txt")):
        git(root, "checkout", "-q", "-b", f"parity/{name}", "main")
        (root / filename).write_text(f"{name}\n")
        git(root, "add", "."), git(root, "commit", "-q", "-m", name)
    git(root, "checkout", "-q", "main")
    return root


def test_overlapping_branches_are_reported_and_nothing_is_merged(repository_with_branches):
    lines = []
    with pytest.raises(parity_integrate.IntegrationError, match="Refusing to merge"):
        parity_integrate.merge_branches(repository_with_branches, ["A1", "A3"], {}, plan_only=False, allow_conflicts=False, out=lines.append)
    assert any("one.txt: A1, A3" in line for line in lines)
    assert not (repository_with_branches / "one.txt").exists()


def test_disjoint_branches_merge_in_order(repository_with_branches):
    merged = parity_integrate.merge_branches(repository_with_branches, ["A2", "A1"], {"A1": ("A2",)}, plan_only=False, allow_conflicts=False, out=lambda line: None)
    assert merged == ["A2", "A1"]
    assert (repository_with_branches / "one.txt").exists() and (repository_with_branches / "two.txt").exists()


def test_plan_only_merges_nothing(repository_with_branches):
    parity_integrate.merge_branches(repository_with_branches, ["A1", "A2"], {}, plan_only=True, allow_conflicts=False, out=lambda line: None)
    assert not (repository_with_branches / "one.txt").exists()


def test_a_missing_branch_is_refused(repository_with_branches):
    with pytest.raises(parity_integrate.IntegrationError, match="does not exist"):
        parity_integrate.merge_branches(repository_with_branches, ["Z9"], {}, plan_only=True, allow_conflicts=False, out=lambda line: None)
