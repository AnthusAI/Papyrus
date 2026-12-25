Feature: A verb that moved onto the caller's token is one new file
  A command that used to need an AWS login moves by adding one module to papyrus_content/parity. The module declares its verbs, their least role and
  where each is offered; nothing shared is edited. The module is found, its verbs join the grammar, and every call goes through the role gate and leaves an audit
  record. With no module present nothing changes.

  Scenario: With no parity module the registry and grammar are untouched
    Given the package of parity modules holds none
    Then the merged registry and grammar are the ones given

  Scenario: A dropped module is found and its verbs join the grammar
    Given a parity module dropped into a package
    When the parity modules are merged
    Then the grammar has the verb "parityexample notes purge"
    And the verb "parityexample notes purge" runs a registered command

  Scenario: An editor is refused an admin verb and the refusal is audited
    Given a parity module dropped into a package
    When an editor runs "parityexample notes purge"
    Then the run is refused as for the admin group
    And the audit record says "refused"

  Scenario: An agent's admin write quotes whose instruction it followed
    Given a parity module dropped into a package
    When an agent of an admin runs "parityexample notes purge" without an instruction
    Then the run is refused for the missing instruction
    When an agent of an admin runs "parityexample notes purge" quoting an instruction
    Then the run is done
    And the audit record says "done"

  Scenario: A moved verb is withheld on a shared stack unless it says otherwise
    Given a parity module dropped into a package
    When the parity modules are merged
    Then on a shared stack "parityexample notes purge" is withheld
    And on a shared stack "parityexample notes list" is offered
