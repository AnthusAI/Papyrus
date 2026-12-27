Feature: A client that names no tenant cannot write a bare index key on a tenant's row
  On a site whose rows carry a tenant, a Story's head stage key and its other index keys are stored with the tenant in front, and every
  list the site reads asks for them that way. The client adds the tenant from its own setting, so a caller that forgot to name the
  tenant used to save the bare key: the row kept its tenant, left the lists the site reads, and nothing failed. The client now stops
  such a write, whichever caller forgot the tenant, and says which setting is missing and how to give it. A site with no tenant, and a client that names the tenant, are unchanged.

  Scenario: Moving a tenant's Story to another stage through a client with no tenant is refused
    Given the site holds a Story row that carries the tenant "mom"
    And an authoring client that names no tenant
    When the client moves the Story to the stage "spiked"
    Then the write is refused because the row belongs to the tenant "mom" and the client names none
    And the refusal names the missing setting and how to give it for the tenant "mom"
    And no change was sent to the site

  Scenario: Saving a tenant's Story in place through a client with no tenant is refused
    Given the site holds a Story row that carries the tenant "mom"
    And an authoring client that names no tenant
    When the client saves the Story in place with a head stage key
    Then the write is refused because the row belongs to the tenant "mom" and the client names none
    And no change was sent to the site

  Scenario: Saving a new version copied from a tenant's Story through a client with no tenant is refused
    Given an authoring client that names no tenant
    When the client creates a Story row that carries the tenant "mom" and a head stage key
    Then the write is refused because the row belongs to the tenant "mom" and the client names none
    And no change was sent to the site

  Scenario: A new Story filed through a client with no tenant is still saved
    Given the site holds no row for the Story
    And an authoring client that names no tenant
    When the client saves the Story in place with a head stage key
    Then the change sent to the site carries the head stage key "reporting"

  Scenario: A site with no tenant still writes the bare key
    Given the site holds a Story row that carries no tenant
    And an authoring client that names no tenant
    When the client moves the Story to the stage "spiked"
    Then the change sent to the site carries the head stage key "spiked"

  Scenario: A client that names the tenant writes the key with the tenant in front
    Given the site holds a Story row that carries the tenant "mom"
    And an authoring client that names the tenant "mom"
    When the client moves the Story to the stage "spiked"
    Then the change sent to the site carries the head stage key "mom#spiked"
