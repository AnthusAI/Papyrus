Feature: Concept curation runs on the caller's own sign-in from the command line and the connector
  Renaming a Concept, editing its aliases, linking two Concepts, listing duplicate pairs and names, writing the registry, naming a cluster and importing the relation types
  run their existing functions on the caller's token, with no AWS credentials. An editor may run each of them except the relation-type import, which is for the admin group.

  Scenario: An editor renames a Concept on their own sign-in
    Given a site whose acting group is "editor" holds two accepted Concepts
    When the person runs the curation verb "knowledge concepts rename" for "person--ada" with the new name "Augusta Ada King"
    Then the curation answer says one Concept record was updated
    And the site received a review write and no AWS service was reached

  Scenario: An editor links two Concepts
    Given a site whose acting group is "editor" holds two accepted Concepts
    When the person links "person--ada" to "person--grace" with the words "Both wrote early programs."
    Then the curation answer says the link was created

  Scenario: An editor is refused the relation-type import and an admin runs it
    Given a site whose acting group is "editor" holds two accepted Concepts
    When the person runs the curation verb "knowledge concepts import-relation-types" with no arguments
    Then the curation call is refused with a message that names the admin group
    Given a site whose acting group is "admin" holds two accepted Concepts
    When the person runs the curation verb "knowledge concepts import-relation-types" with no arguments
    Then the curation answer exits with code 0

  Scenario: The registry file comes back in the answer
    Given a site whose acting group is "editor" holds two accepted Concepts
    When the person runs the curation verb "knowledge concepts write-registry" with no arguments
    Then the curation answer holds a registry file that lists "person--grace"
