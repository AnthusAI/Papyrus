@backend @concept-management-connector
Feature: An agent working for an editor makes a Concept, gives it a page and sees its tag on the live Story page, all over the connector
  Ryan, 2026-12-15: "Done when: an agent can create a Concept, tag a story with it and see it on the live page, all over the connector." Creating a Concept, describing it
  and giving it a public page are the editor's own work, so they run on the signed-in lane (the papyrus_write tool and the signed-in CLI) with no AWS credentials: the
  site's own mutations check the editor role and record who decided. A Story shows a Concept as a tag only when the Concept is accepted and its page is published,
  so tagging a Concept that has no page publishes the page, unless an editor set the Concept to have none, and the answer says in words that such a tag will not show.
  The concepts checklist step is done only when at least one tag shows on the live page. The scenarios run the real handlers against a stand-in for the site that
  records the mutations it is sent; the page, tag and checklist scenarios run the real code over stored data. Nothing here reaches a real site, login or AWS.

  Scenario: An agent's editor session creates a Concept with its names and its words
    When an agent signed in as an editor creates the Concept "Post-quantum cryptography" over the connector
    Then the site made an accepted Concept with its other names and its description, with the words recorded as the agent's
    And creating it again finds the same Concept and makes no second one

  Scenario: An agent creates a person, an organization or another kind of Concept through the site's own operation
    When an agent signed in as an editor creates a person Concept over the connector
    Then the site's operation made it with the operator command's checks, and no editor Concept was made for it

  Scenario: A Concept of another kind needs no aliases or description
    When an agent signed in as an editor creates a person Concept giving only its name and kind
    Then the site was sent no empty argument and its own check accepts what was sent

  Scenario: A Concept cannot take a name another Concept holds
    When an agent signed in as an editor creates a Concept whose alias another Concept holds
    Then the creation is refused in words and nothing is written

  Scenario: A reader or a session with no rights is refused
    When a reader and a session with no rights try to create a Concept
    Then both are refused and the site was sent nothing

  Scenario: Giving a Concept a page publishes it, and declining it does not
    When an agent signed in as an editor sets one Concept to have a page and another to have none
    Then the page of the first is published and the decision is recorded, and nothing is published for the second

  Scenario: An agent describes a Concept and accepts the description
    When an agent signed in as an editor describes a Concept and accepts its description
    Then the description is recorded as the agent's

  Scenario: Tagging a Story with a Concept that has no page publishes its page
    When an agent tags a Story with a Concept that has no page
    Then the page was published with its review stamp and the tag shows on the live page

  Scenario: A Concept an editor set to have no page keeps that choice and the answer warns
    When an agent tags a Story with a Concept an editor set to have no page
    Then no page was published and the answer says the tag will not show on the live Story page

  Scenario: Tagging again gives an existing tag its page
    When an agent tags a Story again with a Concept whose tag exists but has no page
    Then the page was published for the existing tag

  Scenario: The concepts step passes only when a tag shows on the live page
    When the concepts step is closed on a Story whose tags have no page, and then on one whose tag shows
    Then the first is refused naming the tags that will not show and the command that fixes each, and the second is accepted

  Scenario: A Story page shows a tag of any kind of Concept once its page is published
    When the Stories of a site are read for the Concepts they are about
    Then a tag shows only with a published page, for every kind of Concept, and the page flag never disagrees with the Story page
