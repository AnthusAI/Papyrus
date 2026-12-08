Feature: The Amplify build applies the site's agent definitions after it registers the procedures
  The agent definitions are in Git: the core ones in the Papyrus wheel and the site's own in its repository. The generated production build spec
  runs `python -m papyrus.site_build apply-definitions` right after `python -m papyrus.site_build seed-required`, so a deploy applies every definition with no step done by hand, and
  after the procedures a definition names are registered. The step runs as the Amplify build role on the operator lane, from the site's checkout,
  with the Papyrus version the site pins. It is not allowed to fail quietly: an invalid definition, a definition naming a procedure that is not
  registered, or a failed write fails the build, so a site is never deployed with definitions that disagree with Git. The apply step needs no new
  permission beyond the procedure step's: it reads and writes the site's Automation records through the site's GraphQL API as that step does. The next step,
  `python -m papyrus.site_build sync-schedules --brand <brand id>`, makes the site's schedule group agree with them (one entry for each switched-on agent that names a
  schedule, targeting the site's wake queue) and does need permissions the build role does not have yet: they are listed in docs/automations.md and are
  granted before the release that carries the step. It is held to the same rule and fails the build rather than fail quietly.
  The step after it, `python -m papyrus.site_build write-listeners`, writes the small listener index the Item change feed reads to find the agents that listen for a change (PPY-8a374e); it needs nothing the schedule step does not (docs/automations.md, "The listener index and the Item change feed"). Behaviour of the commands: features_backend/agents/agent-definitions-on-release.feature, features_backend/agents/schedule-trigger.feature and features_backend/agents/item-change-feed.feature. Executable by scripts/test-infra-agent-sync.ts.

  Scenario: The production build applies the agent definitions after the procedures are registered
    Given the generated production build spec of a site
    Then the backend phase runs "python -m papyrus.site_build apply-definitions" after "python -m papyrus.site_build seed-required"
    And it runs as the build role on the operator lane from the site's checkout
    And the step is not followed by a fallback that lets the build continue
    And the step applies and does not only preview or check

  Scenario: The schedule group is reconciled right after the definitions are applied
    Given the generated production build spec of a site
    Then the backend phase runs "python -m papyrus.site_build sync-schedules" right after "python -m papyrus.site_build apply-definitions"
    And it names the site by its brand id and runs as the build role on the operator lane
    And the step is not followed by a fallback that lets the build continue
    And the step reconciles and does not only preview or check

  Scenario: The listener index is written right after the schedule group
    Given the generated production build spec of a site
    Then the backend phase runs "python -m papyrus.site_build write-listeners" right after "python -m papyrus.site_build sync-schedules"
    And it runs as the build role on the operator lane from the site's checkout
    And the step is not followed by a fallback that lets the build continue
    And the step writes and does not only preview or check

  Scenario: The agent steps come before the Alexa sync, which may fail quietly
    Given the generated production build spec of a site
    Then the Alexa sync stays the last backend command

  Scenario: The staging build does not apply agent definitions or touch the schedule group
    Given the generated staging build spec of a site
    Then it does not run "python -m papyrus.site_build apply-definitions"
    And it does not run "python -m papyrus.site_build sync-schedules"
    And it does not run "python -m papyrus.site_build write-listeners"
