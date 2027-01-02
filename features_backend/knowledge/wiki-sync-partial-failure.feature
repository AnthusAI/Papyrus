Feature: One wiki page that cannot be written does not stop the others
  The wiki sync writes a page per accepted entity. A page whose id is held by a row the tenant cannot read (an orphan with no tenant, or another tenant's row) is
  refused by the database with a bare "conditional request failed". The sync says which page and which id, writes every other page, and ends with a failure so a
  person or an agent knows the run is not complete. A second run writes only what is still missing.

  Background:
    Given a publication with a maker "Acme Loom" and a concept "Human oversight" in its graph

  Scenario: The pages after a refused page are written and the failure is named
    Given a row this tenant cannot read holds the id of the page of "Human oversight"
    When the wiki sync is applied and ends with a failure
    Then the failure names the page "wiki/human-oversight" and its id and says the id is held by a row this tenant cannot read
    And the page of "Acme Loom" was written
    And no page of "Human oversight" was written
