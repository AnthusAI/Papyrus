"""bump_consumer finds which generated build spec a site's amplify.yml is, by comparing it with what the current pin prints."""
import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[3] / "infra" / "pipeline" / "bump_consumer.py"
spec = importlib.util.spec_from_file_location("bump_consumer", SCRIPT)
bump = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bump)


def fake_printer(outputs):
    return lambda site, version, app: outputs.get((version, app))


def test_names_the_app_whose_spec_at_the_current_pin_matches(tmp_path, monkeypatch):
    (tmp_path / "amplify.yml").write_text("staging spec\n")
    outputs = {("1.0.0", "cms-production"): "production spec\n", ("1.0.0", "cms-staging"): "staging spec\n"}
    monkeypatch.setattr(bump, "print_buildspec", fake_printer(outputs))
    assert bump.generated_buildspec_app(tmp_path, "1.0.0") == "cms-staging"


def test_a_hand_written_spec_matches_no_app(tmp_path, monkeypatch):
    (tmp_path / "amplify.yml").write_text("hand written\n")
    monkeypatch.setattr(bump, "print_buildspec", fake_printer({("1.0.0", "cms-production"): "production spec\n"}))
    assert bump.generated_buildspec_app(tmp_path, "1.0.0") is None


def test_no_amplify_yml_means_nothing_to_regenerate(tmp_path, monkeypatch):
    monkeypatch.setattr(bump, "print_buildspec", fake_printer({}))
    assert bump.generated_buildspec_app(tmp_path, "1.0.0") is None


def test_a_failed_print_never_matches(tmp_path, monkeypatch):
    (tmp_path / "amplify.yml").write_text("")
    monkeypatch.setattr(bump, "print_buildspec", fake_printer({}))
    assert bump.generated_buildspec_app(tmp_path, "1.0.0") is None
