Feature: Knowledge proposals, Concepts and sections on the papyrus grammar
  An editor or an agent reviews what the newsroom's extractors proposed: Concepts, topic clusters and relations between Concepts. A proposal is named by
  its kind and its key (concept:<node key>, relation:<id>, cluster:<id>), shows the evidence for it and is approved or rejected conditional on the
  revision that was read, so a decision on a row that has since changed is refused. A decision records who made it (an agent always as ai) and, for a
  rejection, why. Merging Concepts moves rows an editor's session cannot, so it is a command-line operator action. Nothing here touches a real site,
  login, network or AWS; the site's review mutation runs against an in-memory graph.

  Scenario: An editor lists the pending concept proposals
    Given an editor signed in to a site with two proposed Concepts and two proposed topic clusters
    When the editor lists the proposals
    Then both proposed Concepts are listed with a proposal id and a revision
    And the topic clusters are listed when the editor asks for that kind

  Scenario: A proposal shows its evidence and affected sources
    Given an editor signed in to a site with two proposed Concepts and two proposed topic clusters
    When the editor shows the proposal "concept:task--voice"
    Then it counts one confirmed and one unconfirmed mention and names the two Stories that mention it

  Scenario: Approving a concept proposal adopts it and confirms its mentions
    Given an editor signed in to a site with two proposed Concepts and two proposed topic clusters
    When the editor approves "concept:task--voice" at the revision they read
    Then the Concept is accepted and its unconfirmed mention is confirmed
    And the site was asked to write both changes conditional on that revision

  Scenario: Rejecting a proposal records the reason
    Given an editor signed in to a site with two proposed Concepts and two proposed topic clusters
    When the editor rejects "concept:task--voice" at the revision they read because "Not a topic we cover"
    Then the Concept is rejected and the decision keeps the reason
    And a reason with an email address is refused

  Scenario: A stale proposal revision is refused
    Given an editor signed in to a site with two proposed Concepts and two proposed topic clusters
    When the editor approves "concept:task--voice" at a revision that is not the current one
    Then the decision is refused as a stale revision and nothing is written

  Scenario: An agent's decision is recorded as ai
    Given an editor signed in to a site with two proposed Concepts and two proposed topic clusters
    When an agent approves "concept:task--voice" at the revision it read
    Then the Concept records the decision as made by ai
    And an agent that asks to record a human decision is refused

  Scenario: A topic cluster is accepted under a new name
    Given an editor signed in to a site with two proposed Concepts and two proposed topic clusters
    When the editor approves the first topic cluster with the name "Voice cloning"
    Then the cluster is accepted and named, and the figures of its run are unchanged

  Scenario: Relation proposals over MCP need a Concept
    Given an editor signed in to a site with two proposed Concepts and two proposed topic clusters
    When the editor lists relation proposals without naming a Concept
    Then the answer asks for a Concept
    And listing the relations of one Concept works

  Scenario: Merging Concepts runs on a signed-in editor's session or with operator credentials
    Given an editor signed in to a site with two proposed Concepts and two proposed topic clusters
    When the editor merges a Concept through the hosted tools
    Then the site's own function is asked to merge it, which checks the editor
    And with operator credentials a merge on a stale revision of the duplicate is refused

  Scenario: A new section is created disabled
    Given an editor signed in to a site with the section "security"
    When the editor creates the section "trust" with a title, a mission and a policy
    Then the new section is hidden and takes the site's id prefix
    And creating a section that already exists is refused

  Scenario: An MCP session turns a hidden section on
    Given an editor signed in to a site with the section "security"
    And the site has a hidden section "agents"
    When the MCP session writes "knowledge sections update --id agents --enabled"
    Then the MCP answer succeeds and the section "agents" is shown
    And the section "agents" is hidden again when the MCP session writes "knowledge sections update --id agents --enabled=false"

  Scenario: An MCP session changes a section's mission with inline text
    Given an editor signed in to a site with the section "security"
    When the MCP session writes "knowledge sections update --id security --editorial-mission 'Cover threat intelligence.' --dry-run"
    Then the MCP answer succeeds and the section "security" keeps its mission
    And the section "security" has the mission "Cover threat intelligence." when the MCP session writes "knowledge sections update --id security --editorial-mission 'Cover threat intelligence.'"

  Scenario: An MCP session links a core concept to a section and lists it
    Given an editor signed in to a site with the section "security"
    When the MCP session writes "knowledge sections link-concept --section security --concept maker--lab --note 'The lab.'"
    Then the MCP answer succeeds and the MCP session reads "knowledge sections list-concepts --section security" naming "Some Lab"
    And the section "security" has no core concepts when the MCP session writes "knowledge sections unlink-concept --section security --concept maker--lab"

  Scenario: The section commands are offered over MCP, and a section seed file goes as its text
    Then the hosted tools offer "knowledge sections update, knowledge sections list-concepts, knowledge sections link-concept, knowledge sections unlink-concept, knowledge sections import-from-file"
    And the hosted tools take the text of the file for "knowledge sections import-from-file" and no path
