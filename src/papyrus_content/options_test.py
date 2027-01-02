import pytest

from papyrus_content.options import parse_options


def test_a_flag_that_takes_a_value_is_refused_bare_and_says_what_it_expects() -> None:
    values = {"automation": "an automation ID"}
    assert parse_options(["--automation", "site.story-localize", "--json"], values=values) == {"automation": "site.story-localize", "json": True}
    for flags in (["--automation"], ["--automation", "--json"]):
        with pytest.raises(ValueError, match="--automation needs a value: an automation ID"):
            parse_options(flags, values=values)


def test_a_switch_the_command_does_not_name_as_valued_stays_a_switch() -> None:
    assert parse_options(["--dry-run", "--automation", "x"], values={"automation": "an automation ID"}) == {"dry-run": True, "automation": "x"}
    assert parse_options(["--automation"]) == {"automation": True}   # a command that names no valued flags parses as it always did
