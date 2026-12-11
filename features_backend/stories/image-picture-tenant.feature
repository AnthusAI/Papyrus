Feature: Picture commands act as the site's tenant
  A dedicated site can carry a tenant on its rows: every Story, Reference and doctrine row of Machines on Machines is stamped with its tenant. The image function reads and writes as that
  tenant, from its own environment (an upload slot and a candidate from an uploaded file are made by the signed-in session's own client, which already acts as the tenant; the picture from
  an address and apply run in the image function), exactly as the stories commands and the tools function do, so the editorial tenant check passes for the site's own rows and every row the function
  writes is stamped the same way. A row stamped with another tenant is still not found, and a function whose environment names no tenant is never let past the check.

  Background:
    Given I am signed in as an editor of the site holding no AWS credentials
    And a dedicated site whose rows carry the tenant "machines-on-machines"
    And a Story "story-1" with no cover

  Scenario: A candidate from an address and apply both find the Story
    Given the image function's environment names the tenant "machines-on-machines"
    When an agent brings a picture in from an address for "story-1" on the hosted tools
    Then the hosted tools answer with a candidate
    When the agent applies that candidate as the cover of "story-1" on the hosted tools
    Then story-1 has a new draft version that names the stored cover
    And every row the image function wrote carries the tenant "machines-on-machines"

  Scenario: A Story stamped with another tenant is not found
    Given the image function's environment names the tenant "machines-on-machines"
    And a Story "story-9" stamped with the tenant "someone-else"
    When an agent brings a picture in from an address for "story-9" on the hosted tools
    Then the hosted tools answer "not_found" and write nothing

  Scenario: A function whose environment names no tenant is refused the site's rows
    Given the image function's environment names no tenant
    When an agent brings a picture in from an address for "story-1" on the hosted tools
    Then the hosted tools answer "not_found" and write nothing
