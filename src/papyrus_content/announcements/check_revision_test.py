"""The version of the checks a Delivery was judged by (the behaviour is features_backend/announcements/x-announcement-recovery.feature)."""
from pathlib import Path

from papyrus_content.announcements import check_revision


def test_the_fingerprint_changes_when_a_check_module_changes_and_not_otherwise(tmp_path: Path):
    for name in ("a.py", "b.py"):
        (tmp_path / name).write_text("one\n")
    names = ("a.py", "b.py")
    before = check_revision.fingerprint(tmp_path, names)
    assert check_revision.fingerprint(tmp_path, names) == before
    (tmp_path / "b.py").write_text("two\n")
    assert check_revision.fingerprint(tmp_path, names) != before
    (tmp_path / "b.py").write_text("one\n")
    assert check_revision.fingerprint(tmp_path, names) == before


def test_the_checks_the_code_has_now_are_read_from_the_modules_that_decide_a_post():
    root = Path(check_revision.__file__).resolve().parents[1]
    assert all((root / name).is_file() for name in check_revision.CHECK_MODULES)
    assert len(check_revision.current()) == 16 and check_revision.current() == check_revision.fingerprint(root)
