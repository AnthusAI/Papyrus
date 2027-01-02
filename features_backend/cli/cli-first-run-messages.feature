Feature: The first-run messages of the command line say what to type
  A person who has just installed the command line meets three messages before anything else works: login, the version notice and the provenance declaration. Each says the
  exact thing to do. Login takes a site's host name, so a bare site name (a word with no dot) is told the form of a host name instead of being sent to the network and reported
  as unreachable. The version notice names the one upgrade command for the way this command line was installed, found from the running interpreter's environment path: a uv tool
  directory, a pipx environment, or else pip. A missing provenance declaration shows the one line a person types, and points agents to the guide.

  Scenario: A site name without a dot is told that login takes the host name
    When the person tries to log in to "machines-on-machines"
    Then the login is refused without any network call
    And the message says "takes the site's host name"
    And the message says "papyrus login newsroom.machines-on-machines.anth.us"
    And the message does not say "check the name and your connection"

  Scenario: A host name is read from the network as before
    When the person tries to log in to "newsroom.machines-on-machines.anth.us" and the site cannot be reached
    Then the message says "Could not reach newsroom.machines-on-machines.anth.us"

  Scenario: A uv tool install is told only the uv command
    Given the command line runs from "/Users/ryan/.local/share/uv/tools/papyrus-newsroom"
    Then the upgrade command is "uv tool upgrade papyrus-newsroom"

  Scenario: A pipx install is told only the pipx command
    Given the command line runs from "/Users/ryan/.local/pipx/venvs/papyrus-newsroom"
    Then the upgrade command is "pipx upgrade papyrus-newsroom"

  Scenario: Any other install is told the pip command
    Given the command line runs from "/work/.venv"
    Then the upgrade command is "python -m pip install --upgrade papyrus-newsroom"

  Scenario: A missing provenance declaration shows the line a person types
    Given no provenance is declared in the shell
    When a command needs the provenance declaration
    Then the message says `export PAPYRUS_PROVENANCE='{"actorKind":"person"}'`
    And the message says "papyrus guide provenance"
