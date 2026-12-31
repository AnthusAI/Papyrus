from papyrus_content.command_registry import GRAMMAR


def test_the_connector_form_of_add_policies_takes_the_scope_the_command_line_takes():
    verb = next(verb for verb in GRAMMAR if verb.route == "guidelines:add-policies")
    assert verb.flags["scope"] == "scope"
