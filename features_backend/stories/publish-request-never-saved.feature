@backend
Feature: A publish request works for a Story that was created and never saved
  A Story that was created and never saved has only its first version, which is a draft. Publishing accepts that version, so asking for a person's
  approval to publish it works the same way; the request is tied to that version and goes stale when the Story is saved.

  Scenario: A person's approval is requested for the first version of a Story that was never saved
    Given a Story that was created and never saved, on a site that needs a person's approval to publish
    When an agent requests approval to publish its first version
    Then the request is pending for that version
    And asking again for an older version is refused as stale

  Scenario: A Story saved since is a stale request
    Given a Story that was created and never saved, on a site that needs a person's approval to publish
    And the Story is saved once, so its first version is no longer the working one
    When an agent requests approval to publish its first version
    Then the request is refused as stale
