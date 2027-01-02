Feature: A daily record of what ran on delegated authority
  `papyrus system authority digest --since TIME` (operator lane, read only) is the record that replaces a human gate while merges and deploys run on an
  agent's word. It lists the pull requests merged into develop or main whose required checks (ts, python) were not green at the merge, from the GitHub API; the
  local change sets executed, from the local operator's run log in the Papyrus state folder; edits to allowed-changes.json and whether the approvals file
  changed with them; and agent-policy changes from the policy's version history. A source that cannot be read is named and never shown as empty. A daily
  workflow (.github/workflows/authority-digest.yml) runs the GitHub and git parts and writes them to the job summary: posting a Kanbus comment is a commit to
  develop, which needs an admin's token the workflow does not have.

  Scenario: A merge whose required check was not green is listed
    Given a pull request merged into develop at noon whose python check was still pending
    When the digest is built for the day
    Then it lists the pull request, who merged it and "python: pending"

  Scenario: A merge with both required checks green is not listed
    Given a pull request merged into develop at noon with ts and python both success
    When the digest is built for the day
    Then the merges section is empty

  Scenario: A check that went green only after the merge does not count
    Given a pull request merged into main at noon whose python check succeeded an hour later
    When the digest is built for the day
    Then it lists the pull request with "python: never reported"

  Scenario: Local change sets come from the run log
    Given the run log holds one change set from yesterday and one from last week
    When the digest is built for the day
    Then it lists yesterday's change set with its stack and each resource change

  Scenario: An edit to allowed-changes.json says whether the approvals file changed with it
    Given a commit edited allowed-changes.json but not the approvals file
    When the digest is built for the day
    Then the edit is listed as "NOT edited in the same commit"

  Scenario: A source that cannot be read is named
    Given GitHub cannot be reached
    When the digest is built for the day
    Then the merges section says it is not available and why, and the other sections are still listed
