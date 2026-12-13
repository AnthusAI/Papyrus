Feature: Observe is the dry run: the agent runs its real procedure, its writes are answered "would do", and the run lists what it would have written
  At the rung observe an agent runs its real procedure. A read is allowed, as at every rung. A write is answered by the one gate as "would do": the call does not happen, no record
  changes except the agent's own run, no review request is raised and the run does not end asked, and the run records what it would have written, by name and id and never by
  text. This is the one dry-run mechanism for agents; no per-feature dry-run flag is added. Raising the rung in the site's policy document, with no change to any code, makes the
  same procedure write. What the agent may do is still the site's policy: an agent that is off or paused is blocked at observe as at every rung, and an operation no agent may ever do
  is still blocked, never "would do".

  Scenario: A write at observe is what the run would do and changes nothing
    Given a site where "illustrate" is at "observe"
    And an agent run of "illustrate"
    When the agent calls "image_apply"
    Then the gate answers "would_do"
    And the write did not happen
    And the run raises 0 review requests
    And the run declares no outcome of its own
    And the run lists "image_apply" on "story-1" as what it would have done, and nothing it wrote

  Scenario: A read at observe happens
    Given a site where "illustrate" is at "observe"
    And an agent run of "illustrate"
    When the agent calls "image_search"
    Then the gate answers "allowed"

  Scenario: Raising the rung makes the same call write
    Given a site where "illustrate" is at "observe"
    And an agent run of "illustrate"
    When the agent calls "image_apply"
    Then the gate answers "would_do"
    And the write did not happen
    When an admin raises "illustrate" to "draft" because "Its dry runs read well"
    And an agent run of "illustrate"
    And the agent calls "image_apply"
    Then the gate answers "allowed"
    And the write happened once
    And the run lists "image_apply" on "story-1" as a write and nothing it would have done

  Scenario: An operation no agent may ever do is blocked at observe, never would do
    Given a site where "illustrate" is at "observe"
    And an agent run of "illustrate"
    When the agent calls "announcements_settings_set"
    Then the gate answers "blocked"
    And the write did not happen

  Scenario: A paused agent is blocked at observe
    Given a site where "illustrate" is at "observe"
    And an admin paused "illustrate" because "Checking a bad run"
    And an agent run of "illustrate"
    When the agent calls "image_apply"
    Then the gate answers "blocked"

  Scenario Outline: The rating agent's real procedure at observe writes nothing and lists its suggestions, and at propose writes the same ones
    Given a site backend with the published procedure "rate_items"
    And the automation "rate" runs that procedure
    And the automation is adopted as "rate"
    And the policy sets "rate" to "<rung>"
    And the site has these published Stories nobody has rated
      | story   | title                  | model says |
      | story-a | A routine release note | 3          |
    When the daily wake arrives for the automation
    And the run's conduct is read from its record
    Then the run proposes 1 rating: "story-a" at 3 stars
    And the run record counts 1 looked at and <written> written
    And the conduct lists <would> things the run would have done
    And the conduct lists <writes> writes

    Examples:
      | rung    | written | would | writes |
      | observe | 0       | 1     | 0      |
      | propose | 1       | 0     | 2      |
