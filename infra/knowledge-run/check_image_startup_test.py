import check_image_startup as check


def test_a_missing_declared_actor_is_a_refusal():
    assert check.verdict_of("Set PAPYRUS_PROVENANCE for the CLI session.") == "PAPYRUS_PROVENANCE"


def test_the_wrong_lane_an_unknown_flag_and_an_unknown_command_are_refusals():
    assert check.verdict_of("papyrus knowledge runs run-cloud-stage is an operator command.") == "is an operator command"
    assert check.verdict_of("Unknown flag '--auth'.\nUsage: papyrus knowledge concepts write-registry") == "Unknown flag"
    assert check.verdict_of("Unexpected argument run-cloud-stage.") == "Unexpected argument"


def test_a_command_that_got_as_far_as_the_network_or_its_settings_is_accepted():
    assert check.verdict_of("KNOWLEDGE_PUBLICATION is not set") is None
    assert check.verdict_of("Traceback (most recent call last):\n  ...\nbotocore.exceptions.NoCredentialsError: Unable to locate credentials") is None


def test_an_unexplained_traceback_is_a_refusal():
    assert check.verdict_of("Traceback (most recent call last):\n  File x\nImportError: cannot import name y") == "Traceback (most recent call last)"


def test_it_starts_the_ten_stage_commands_and_every_command_the_stage_fixtures_pin():
    commands = check.commands_of_every_stage({"shipped_commands.json": [["git", "init"], ["papyrus", "knowledge", "concepts", "write-registry", "--out", "<work>/registry.json"]]})
    assert [command[5] for command in commands[:10]] == list(check.STAGE_NAMES)
    assert any(command[:4] == ["papyrus", "knowledge", "concepts", "write-registry"] for command in commands)
    assert not any("<work>" in word for command in commands for word in command)
    assert not any(command[0] == "git" for command in commands)
