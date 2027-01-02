"""The first-run messages: login's host name, the install's upgrade command, the provenance line (the Gherkin is features_backend/cli/cli-first-run-messages.feature)."""
import pytest

from papyrus_content import cli_user_auth as auth
from papyrus_content import site_selection, story_provenance


class Unreachable:
    calls = 0

    def open(self, *args, **kwargs):
        Unreachable.calls += 1
        raise OSError('down')


def test_a_site_name_without_a_dot_is_told_the_form_of_a_host_name_and_never_reaches_the_network():
    Unreachable.calls = 0
    with pytest.raises(auth.AuthError) as refused:
        auth.discover('machines-on-machines', opener=Unreachable())
    message = str(refused.value)
    assert "takes the site's host name" in message and 'papyrus login newsroom.machines-on-machines.anth.us' in message
    assert 'check the name and your connection' not in message and Unreachable.calls == 0


def test_a_host_name_with_a_port_and_localhost_are_still_read():
    for site in ('newsroom.x.anth.us', 'localhost:3000'):
        with pytest.raises(auth.AuthError, match='Could not reach'):
            auth.discover(site, opener=Unreachable())


@pytest.mark.parametrize('prefix,command', [
    ('/Users/u/.local/share/uv/tools/papyrus-newsroom', 'uv tool upgrade papyrus-newsroom'),
    ('/Users/u/.local/pipx/venvs/papyrus-newsroom', 'pipx upgrade papyrus-newsroom'),
    ('/opt/venv', 'python -m pip install --upgrade papyrus-newsroom'),
])
def test_the_upgrade_command_is_the_one_for_the_installer(prefix, command):
    assert site_selection.upgrade_command(prefix) == command


def test_the_doctor_names_only_the_installers_upgrade_command(monkeypatch):
    from papyrus_content import cli_doctor
    monkeypatch.setattr(site_selection.sys, 'prefix', '/Users/u/.local/share/uv/tools/papyrus-newsroom')
    assert site_selection.upgrade_hint() == 'Upgrade with `uv tool upgrade papyrus-newsroom`.'
    assert cli_doctor.upgrade_command() == 'uv tool upgrade papyrus-newsroom'


def test_the_missing_provenance_error_has_the_line_for_a_person_and_the_guide_for_agents(monkeypatch):
    monkeypatch.delenv(story_provenance.DECLARATION_ENV, raising=False)
    with pytest.raises(ValueError) as refused:
        story_provenance.cli_declaration()
    message = str(refused.value)
    assert """export PAPYRUS_PROVENANCE='{"actorKind":"person"}'""" in message and 'papyrus guide provenance' in message
