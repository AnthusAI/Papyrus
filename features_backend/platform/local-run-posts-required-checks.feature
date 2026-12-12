Feature: A run on our own hardware reports under the names the branch rules require
  The rulesets for develop and main require two checks, ts and python. GitHub's hosted runners queued them for up to 45 minutes, so the same
  suite runs on the machine we code on (scripts/ci-local) and its result is posted as two commit statuses with those exact names; the rules do
  not change. A check is success only when every group of it ran and passed. Nothing missing is ever taken for a pass, and nothing in a
  status says anything about the machine, its user or its paths. The private site repos trust a local script by convention; this adds the one
  part the rulesets can see. The code tree in the description is the key reuse_green_tests.py already uses.

  Scenario: A complete passing run reports both checks as success
    Given a ci-local report in which every group passed on code tree T
    When the statuses are worked out
    Then ts and python are both success
    And each description names the code tree T

  Scenario: A failed group fails only its own check and names the group
    Given a ci-local report in which the group python-behave failed
    When the statuses are worked out
    Then python is failure and its description names python-behave
    And ts is success

  Scenario: A run that left a group out never counts as a pass
    Given a ci-local report that has no result for the group ts-test
    When the statuses are worked out
    Then no ts status is posted and the reason names ts-test
    And python is success

  Scenario: The statuses go to the head commit under the required names
    Given a ci-local report in which every group passed on code tree T
    When the statuses are posted for a head commit
    Then exactly two statuses reach that commit, named ts and python

  Scenario: A status carries nothing about the machine
    Given a ci-local report in which every group passed on code tree T
    When the statuses are worked out
    Then no description holds a path, a host name or an email address

  Scenario: The groups of the two checks are the groups of ci-local
    When the groups of ci-local and of the two checks are compared
    Then they are the same groups
