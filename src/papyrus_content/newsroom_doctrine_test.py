"""Writing a publication's doctrine needs the file named; describing a choice reports the file and its mission."""
from unittest import mock

import pytest

from papyrus import cli
from papyrus_content.newsroom_doctrine import (DEFAULT_PUBLICATION_DOCTRINE_PATH, describe_doctrine_choice,
                                               require_explicit_doctrine)


def test_a_writing_run_without_the_flag_is_refused_in_plain_language_naming_the_flag():
    with pytest.raises(ValueError) as error:
        require_explicit_doctrine({}, "references decide-relevance --apply")

    message = str(error.value)
    assert "--doctrine <path>" in message
    assert "Threat Intelligence" in message
    assert "references decide-relevance --apply" in message


def test_a_flag_without_a_value_does_not_count_as_naming_a_file():
    with pytest.raises(ValueError):
        require_explicit_doctrine({"doctrine": True}, "references decide-relevance --apply")


def test_a_named_doctrine_file_is_accepted():
    require_explicit_doctrine({"doctrine": "corpora/x.yml"}, "references decide-relevance --apply")


def test_describing_no_file_reports_the_default_and_its_first_mission_line():
    choice = describe_doctrine_choice()

    assert choice["isDefault"] is True
    assert choice["path"] == str(DEFAULT_PUBLICATION_DOCTRINE_PATH.resolve())
    assert choice["firstMissionLine"].startswith("An example publication")


def test_import_doctrine_without_a_usable_site_sign_in_exits_before_any_write(capsys):
    """The verb now runs as the caller's token (parity/A07.py), so with no usable site sign-in it is refused at the sign-in or the role gate; the missing seed file is refused by the handler (parity/A07_test.py)."""
    with mock.patch("papyrus_content.newsroom_commands.create_authoring_client") as client:
        exit_code = cli.main(["--allow-cross-root", "knowledge", "doctrine", "import-from-file"])

    assert exit_code != 0
    error_text = capsys.readouterr().err
    assert "papyrus login" in error_text or "knowledge doctrine import-from-file" in error_text
    client.assert_not_called()
