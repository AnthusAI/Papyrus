import pytest

from .command_grammar import CommandLineError, Guide, Help, Run, parse_command, tokenize, usage_line, verb_schema
from .command_registry import BY_PATH


def parse(line, **kwargs):
    return parse_command(tokenize(line), **kwargs)


def error(line, **kwargs):
    with pytest.raises(CommandLineError) as raised:
        parse(line, **kwargs)
    return raised.value


def test_tokenize_splits_quoted_words_without_a_shell():
    assert tokenize('papyrus stories search "a b" "$(rm -rf x)" `id` ; $HOME') == ["papyrus", "stories", "search", "a b", "$(rm -rf x)", "`id`", ";", "$HOME"]


def test_tokenize_refuses_an_unclosed_quote():
    refused = error('stories search "oops')
    assert (refused.code, refused.message, refused.usage) == ("invalid_command", "Unclosed quote in command.", "papyrus help")
    assert error("x" * 4001).code == "invalid_command"


def test_flag_value_forms_are_equivalent():
    forms = ["stories show s1 --version 3", "stories show s1 --version=3", "papyrus stories show --id s1 --version 3", "stories show -- s1 --version=3"]
    results = [parse(line).arguments for line in forms[:3]]
    assert results[0] == results[1] == results[2] == {"lineageId": "s1", "version": 3}


def test_boolean_flags_take_no_value_and_accept_equals_true_or_false():
    assert parse("stories procedure show s1 --verbose").arguments == {"lineageId": "s1", "verbose": True}
    assert parse("stories procedure show s1 --verbose=false").arguments["verbose"] is False
    assert error("stories procedure show s1 --verbose=maybe").code == "invalid_argument"
    assert error("stories procedure show s1 --verbose yes").message == "Unexpected argument 'yes'."


def test_positional_and_label_flag_are_the_same_argument():
    assert parse("references show --id r1").arguments == {"lineageId": "r1"}
    assert error("references show r1 --id r2").code == "invalid_argument"


def test_variadic_query_joins_the_remaining_words():
    assert parse("stories search school board budget --limit 5").arguments == {"query": "school board budget", "limit": 5}
    assert parse('knowledge concepts search "city council"').arguments == {"query": "city council"}


def test_typed_values_are_validated_and_errors_name_the_cli_flag():
    assert error("stories search x --limit 0").message == "--limit must be a whole number from 1 to 100."
    assert error("stories show s --version abc").message == "--version must be a whole number of at least 1."
    assert error("references set-rating r --version-id v --revision t --stars 6").message == "--stars must be a whole number from 1 to 5."
    assert error("references reject r --version-id v --revision t --note ''").message == "--note must not be empty."
    assert error("stories search x --limit").message == "--limit needs a value."


def test_missing_required_flag_returns_the_exact_usage_line():
    missing = error("references approve r1 --version-id v1")
    assert missing.code == "missing_argument" and missing.message == "Missing --revision."
    assert missing.usage == "papyrus references approve <id> --version-id VALUE --revision VALUE [--note VALUE] [--reason-code duplicate|low_quality|other|out_of_scope|policy_exclusion|provenance|unavailable] [--on-instruction-of VALUE] [--quote VALUE]"
    assert error("stories show").message == "Missing <id>."
    assert error("assignments show").message == "Missing <id>."


def test_unknown_group_verb_and_flag_suggest_the_closest_name():
    group = error("storys show s1")
    assert (group.code, group.message) == ("unknown_command", "Unknown group 'storys'. Did you mean 'stories'?")
    assert group.usage.startswith("papyrus <group> <verb>")
    verb = error("stories shw s1")
    assert verb.code == "unknown_command" and "Did you mean 'show'?" in verb.message and verb.usage.startswith("papyrus stories <")
    flag = error("stories show s1 --verson 2")
    assert (flag.code, flag.message) == ("unknown_flag", "Unknown flag '--verson'. Did you mean '--version'?")
    assert flag.usage == usage_line(BY_PATH[("stories", "show")])


def test_a_removed_command_name_is_an_ordinary_unknown_command():
    for line in ("stories next s1", "references decide r1", "references concept-search x"):
        refused = error(line)
        assert refused.code == "unknown_command" and "is now" not in refused.message, line


def test_fixed_arguments_are_not_flags():
    refused = error("references approve r1 --version-id v --revision t --decision reject")
    assert refused.code == "unknown_flag"
    assert parse("references approve r1 --version-id v --revision t").arguments["decision"] == "accept"


def test_reject_requires_a_note():
    assert error("references reject r1 --version-id v --revision t").message == "Missing --note."
    assert parse("references reject r1 --version-id v --revision t --note why").arguments["decision"] == "reject"


def test_body_fills_the_declared_argument_and_is_refused_elsewhere():
    run = parse("stories save-revision s1 --version-id v1 --reason why", body="# Text")
    assert run.arguments == {"lineageId": "s1", "expectedCurrentVersionId": "v1", "reason": "why", "body": "# Text"}
    refused = error("stories show s1", body="x")
    assert (refused.code, refused.message) == ("invalid_argument", "papyrus stories show takes no body.")
    assert error("stories save-revision s1 --version-id v1 --reason why").message == "Missing --body."


def test_body_and_body_flag_together_are_refused():
    assert error("stories save-revision s1 --version-id v1 --reason why --body a", body="b").message == "Give the text once: in body or --body."


def test_site_flag_is_taken_from_any_position():
    assert parse("--site news stories show s1").site == "news"
    assert parse("stories show s1 --site=news").site == "news"
    assert parse("stories show s1 --site news", site="News").site == "news"
    assert error("stories show s1 --site a", site="b").code == "invalid_argument"
    assert parse("help --site x").site == "x"


def test_a_verb_the_site_does_not_offer_is_unavailable_not_unknown():
    refused = error("stories save-revision s1", runnable=lambda verb: verb.verb != "save-revision")
    assert (refused.code, refused.message) == ("unavailable", "papyrus stories save-revision is not available on this site.")
    assert refused.usage.startswith("papyrus stories save-revision <id>")


def test_repeated_flag_and_surplus_positional_are_refused():
    assert error("stories search x --limit 1 --limit 2").message == "--limit was given twice."
    assert error("stories show s1 s2").message == "Unexpected argument 's2'."


def test_help_and_guide_forms_parse_to_requests():
    assert parse("") == Help(())
    assert parse("help stories show") == Help(("stories", "show"))
    assert parse("stories show --help") == Help(("stories", "show"))
    assert parse("stories --help") == Help(("stories",))
    assert parse("knowledge concepts -h") == Help(("knowledge", "concepts"))
    assert parse("guide") == Guide(None) and parse("guide --list") == Guide(None)
    assert parse("guide getting-started") == Guide("getting-started")
    assert error("guide --nope").usage == "papyrus guide [--list | <topic>]"
    assert isinstance(parse("stories show s1"), Run)


def test_story_type_flags_name_no_fixed_list_so_a_site_can_offer_any_type():
    for words in ("stories list --type release --status published", "stories search x --type release"):
        run = parse(words)
        assert isinstance(run, Run) and run.arguments["type"] == "release"
    for words in ("stories list", "stories search"):
        verb = BY_PATH[tuple(words.split())]
        assert "enum" not in verb_schema(verb)["properties"]["type"]
        assert "article|post" not in usage_line(verb)
