Feature: An agent signed in as an editor requests publication and finishes the Story alone
  An agent signed in as an editor can request a Story's publication. Where the site needs no approval, that one call publishes it. Where the site
  requires approval, the request is raised for whoever answers it, a person or an agent in a signed-in session, and once it is approved the same call
  publishes the version. The request names the exact draft, so a draft that changed needs a new request, and a Story that would fail the publish checks
  is not sent for approval at all. An unattended run under the site's agent policy never answers a request.

  Scenario: A current draft needs a person's approval
    Given a site requires human publication approval
    When an agent requests publication of its current draft
    Then the version-bound review is opened or reused and the Story stays unpublished

  Scenario: A backend that declares one publication under a tenant asks for approval of its own Story
    Given a tenant-scoped site that declares one publication requires human publication approval
    When an agent requests publication of its current draft
    Then the version-bound review is opened on the condition that the Story belongs to the site's tenant

  Scenario: A tenant-scoped backend without the declaration refuses the request
    Given a tenant-scoped site that does not declare one publication requires human publication approval
    When an agent requests publication of its current draft
    Then the request is refused as unavailable on a tenant-scoped backend and nothing is written

  Scenario: A changed draft cannot receive an outdated request
    Given a site requires human publication approval
    When the Story changes before the request is recorded
    Then the request is refused and nothing is published

  Scenario: An approval is carried out by the next request
    Given a site requires human publication approval
    When a person approves the version
    Then the agent is told to run stories publish, and with a publisher the same call publishes

  Scenario: A site without a gate publishes in the one call
    Given a site does not require publication approval
    When an agent requests publication of its current draft
    Then it is told to run stories publish and no record is written, and with a publisher the same call publishes

  Scenario: An agent in a signed-in session satisfies the gate
    Given a site requires human publication approval
    When an agent answers a previous approval request
    Then that approval lets the version publish

  Scenario: A Story failing publish preflight is not sent for approval
    Given a site requires human publication approval
    When the current draft cannot be published at its placeholder address
    Then no approval request is created

  Scenario: Bootstrap sites can omit the review models
    Given a site excludes its review and editorial model groups
    When the site configures Story publication requests
    Then it omits the operation from discovery and direct requests fail closed
