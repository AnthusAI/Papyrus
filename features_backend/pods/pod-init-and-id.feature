@pod
Feature: papyrus pods create and papyrus pods generate-ids start a pod and mint permanent ids
  `papyrus pods create POD --id-base URL` turns a folder of notes into a level 1 pod: it writes context.jsonld, which names the id base, and the
  generated papyrus.context.jsonld. It changes no note. `papyrus pods generate-ids POD [N]` prints new ids, each the id base followed by a random identifier.
  An id is minted once, written into a note by its owner, and never changed. It is never made from a file name or a path, and nothing in a pod
  reads a site: both commands work on files, with no sign-in, and neither publishes anything.

  Scenario: Init starts a pod in a folder of notes without changing a note
    Given a folder of plain notes with no front matter
    When I run the pod command "papyrus pods create POD --id-base https://example.org/id/"
    Then the pod command exits with status 0
    And the pod has the files "context.jsonld" and "papyrus.context.jsonld"
    And every note is exactly as it was
    When I run the pod command "papyrus pods check POD"
    Then the pod command exits with status 0
    And the pod report says "level: 1 (0 of 2 notes typed)"

  Scenario: Init creates the folder when there is none
    Given no pod folder yet
    When I run the pod command "papyrus pods create POD --id-base https://example.org/id/"
    Then the pod command exits with status 0
    And the pod has the files "context.jsonld" and "papyrus.context.jsonld"

  Scenario: The root context names the id base
    Given a folder of plain notes with no front matter
    When I run the pod command "papyrus pods create POD --id-base https://example.org/id/"
    Then the pod file "context.jsonld" names the id base "https://example.org/id/"

  Scenario Outline: An id base that cannot start ids is refused and nothing is written
    Given a folder of plain notes with no front matter
    When I run the pod command "papyrus pods create POD --id-base <base>"
    Then the pod command exits with status 2
    And the pod report says "Nothing was written"
    And the pod has neither "context.jsonld" nor "papyrus.context.jsonld"

    Examples:
      | base                      |
      | http://example.org/id/    |
      | https://example.org/id    |
      | example.org/id/           |
      | https://example.org/id/?a |

  Scenario: Init records the vocabulary namespace it was given in the generated context
    Given a folder of plain notes with no front matter
    When I run the pod command "papyrus pods create POD --id-base https://example.org/id/ --namespace https://example.org/ns#"
    Then the pod command exits with status 0
    And the pod file "papyrus.context.jsonld" records the vocabulary namespace "https://example.org/ns#"
    When I run the pod command "papyrus pods check POD"
    Then the pod command exits with status 0

  Scenario: Init without a namespace records the Papyrus vocabulary namespace from the relation-types file
    Given a folder of plain notes with no front matter
    When I run the pod command "papyrus pods create POD --id-base https://example.org/id/"
    Then the pod file "papyrus.context.jsonld" records the namespace the shipped relation-types file declares

  Scenario Outline: A namespace that cannot name terms is refused and nothing is written
    Given a folder of plain notes with no front matter
    When I run the pod command "papyrus pods create POD --id-base https://example.org/id/ --namespace <namespace>"
    Then the pod command exits with status 2
    And the pod report says "Nothing was written"
    And the pod has neither "context.jsonld" nor "papyrus.context.jsonld"

    Examples:
      | namespace              |
      | http://example.org/ns# |
      | https://example.org/ns |
      | example.org/ns#        |

  Scenario: Init needs an id base
    Given a folder of plain notes with no front matter
    When I run the pod command "papyrus pods create POD"
    Then the pod command fails with the message "Missing --id-base."

  Scenario: Init refuses a pod that is already level 1 and leaves it alone
    Given a copy of the fixture pod
    When I run the pod command "papyrus pods create POD --id-base https://other.example.org/id/"
    Then the pod command exits with status 2
    And the pod report says "is already a level 1 pod"
    And the pod folder is exactly as it was

  Scenario: Id prints one new id under the id base
    Given a copy of the fixture pod
    When I run the pod command "papyrus pods generate-ids POD"
    Then the pod command exits with status 0
    And the pod prints 1 ids, each starting with "https://example.org/id/"
    And the pod folder is exactly as it was

  Scenario: Id prints as many new ids as asked, all different
    Given a copy of the fixture pod
    When I run the pod command "papyrus pods generate-ids POD 5"
    Then the pod prints 5 ids, each starting with "https://example.org/id/"
    And the printed ids are all different

  Scenario: A new id is accepted by the check
    Given a started pod
    When I run the pod command "papyrus pods generate-ids POD"
    And a note "fresh.md" is written with the printed id as an Article
    And I run the pod command "papyrus pods check POD"
    Then the pod command exits with status 0
    And the pod report says "level: 1 (1 of 1 notes typed)"

  Scenario: An id is not made from a file name
    Given a started pod
    And the pod file "slow-water.md" has this text:
      """
      Words.
      """
    When I run the pod command "papyrus pods generate-ids POD 3"
    Then none of the printed ids contains "slow-water"

  Scenario: Id needs a level 1 pod
    Given a folder of plain notes with no front matter
    When I run the pod command "papyrus pods generate-ids POD"
    Then the pod command exits with status 2
    And the pod report says "run `papyrus pods create"

  Scenario: Id refuses a count that reads as a flag
    Given a started pod
    When I run the pod command "papyrus pods generate-ids POD -2"
    Then the pod command fails with the message "Unknown flag '-2'."

  Scenario Outline: Id takes a whole number of ids
    Given a started pod
    When I run the pod command "papyrus pods generate-ids POD <count>"
    Then the pod command fails with the message "must be a whole number"

    Examples:
      | count |
      | 0     |
      | many  |

  Scenario: Help lists the commands and says they need no sign-in
    When I run the pod command "papyrus pods --help"
    Then the pod command exits with status 0
    And the pod report says "create"
    And the pod report says "generate-ids"
    And the pod report says "check"
    When I run the pod command "papyrus pods check --help"
    Then the pod report says "no sign-in and no site"
    And the pod report says "Reads only"
