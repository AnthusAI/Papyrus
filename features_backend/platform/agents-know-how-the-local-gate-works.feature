Feature: Agents know how the local gate works
  AGENTS.md names the required checks, who posts them and the command that shows the queue; docs/ci-local-gate.md holds the runbook (starting the
  worker on the current machine, sleep, break-glass, forks) once, so no paragraph is repeated. Agents' briefs say never to post `ts` or `python` by hand.

  Scenario: The docs name the required checks
    When an agent reads AGENTS.md
    Then it finds ts and python, who posts them, the command that shows the queue and the link to the runbook

  Scenario: The runbook covers starting, sleeping and break-glass
    When an agent reads docs/ci-local-gate.md
    Then it finds how to start the worker, what happens when the machine sleeps, the break-glass steps and the fork rule

  Scenario: The brief forbids posting the checks by hand
    When an agent reads docs/agent-briefs.md
    Then it says never to post ts or python statuses by hand

  Scenario: The hosted workflow is documented as dispatch only
    When an agent reads AGENTS.md and the runbook
    Then both say tests.yml is dispatch only and must not be re-enabled
