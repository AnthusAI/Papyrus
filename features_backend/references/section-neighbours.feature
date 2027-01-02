Feature: A Section is set automatically only when the Reference's closest editor-filed neighbours agree, and the decision is given them as evidence
  Ryan approved this on 2026-12-13, from the read-only backtest on Machines on Machines. The 10 nearest References that an editor filed in a Section,
  weighted by similarity, name the editor's Section 84.6% of the time; when at least 70% of their weight is one Section, 96%; when all ten agree, 100%; below 70%,
  about half. So the section agent asks the site's vector index for those neighbours, tells the selector in a plain sentence what they chose, and sets a Section
  automatically only when the selector's choice clears its learned threshold AND is the neighbours' majority with at least 70% of the vote. Otherwise the Reference is
  left for an editor, with the reason. A Section a machine set (cyclotron, agent, rule) never votes, so the selector never learns from itself. Where the neighbours
  cannot be asked (no vector, too few editor-filed neighbours) the threshold alone decides, as before, and the record says the neighbour check was not available.
  Everything here is synthetic: an in-memory data client and vector index, a scripted decision model and a local folder for the bucket.

  Background:
    Given a site "alpha" whose Sections are Security, Music and Art, with a taught cyclotron and an approved Section proof
    And the site lets the section agent write at the rung "publish_soft"

  Scenario: Neighbours that agree let the selector's Section stand, and the decision was given them as evidence
    Given the ten closest editor-filed References of "ref-1" are 9 in "alpha#security" and 1 in "alpha#music"
    And Reference "ref-1" titled "Clearly a security exploit walkthrough" was accepted with no section and has a vector
    When the Reference "ref-1" is accepted and the section agent wakes
    Then the run ends "acted" with the reason "set"
    And the Reference "ref-1" is in the section "alpha#security"
    And the section reason of "ref-1" says "9 of the 10 closest editor-filed References are in Security, 1 in Music."
    And the selector was told "9 of the 10 closest editor-filed References are in Security, 1 in Music." about "ref-1"

  Scenario: Neighbours that favour another Section leave the Reference for an editor, with the reason
    Given the ten closest editor-filed References of "ref-2" are 10 in "alpha#music"
    And Reference "ref-2" titled "Clearly a security exploit walkthrough" was accepted with no section and has a vector
    When the Reference "ref-2" is accepted and the section agent wakes
    Then the run ends "nothing" with the reason "neighbours_disagree"
    And the Reference "ref-2" has no section
    And the section agent detail says "favour Music"

  Scenario: Neighbours who are split below the measured cut leave it for an editor
    Given the ten closest editor-filed References of "ref-3" are 6 in "alpha#security" and 4 in "alpha#music"
    And Reference "ref-3" titled "Clearly a security exploit walkthrough" was accepted with no section and has a vector
    When the Reference "ref-3" is accepted and the section agent wakes
    Then the run ends "nothing" with the reason "neighbours_disagree"
    And the Reference "ref-3" has no section
    And the section agent detail says "below the 70% cut"

  Scenario: A Section a machine set never counts as a neighbour's choice
    Given the closest References of "ref-4" were all filed by the machine in "alpha#music", and ten farther ones by editors in "alpha#security"
    And Reference "ref-4" titled "Clearly a security exploit walkthrough" was accepted with no section and has a vector
    When the Reference "ref-4" is accepted and the section agent wakes
    Then the run ends "acted" with the reason "set"
    And the section reason of "ref-4" says "All 10 of the closest editor-filed References are in Security."

  Scenario: A Reference with no vector keeps the current behaviour and the record says the neighbour check was not available
    Given Reference "ref-5" titled "Clearly a security exploit walkthrough" was accepted with no section and has no vector
    When the Reference "ref-5" is accepted and the section agent wakes
    Then the run ends "acted" with the reason "set"
    And the Reference "ref-5" is in the section "alpha#security"
    And the section reason of "ref-5" says "Neighbour check: not available, this Reference has no summary vector in the site's index yet."

  Scenario: Too few editor-filed neighbours is not available either, and says how many there were
    Given only 4 editor-filed References are among the nearest of "ref-6"
    And Reference "ref-6" titled "Clearly a security exploit walkthrough" was accepted with no section and has a vector
    When the Reference "ref-6" is accepted and the section agent wakes
    Then the run ends "acted" with the reason "set"
    And the section reason of "ref-6" says "only 4 of the"

  Scenario: An unsure selector is not second-guessed: neighbours only gate a choice that cleared the threshold
    Given the ten closest editor-filed References of "ref-7" are 10 in "alpha#security"
    And Reference "ref-7" titled "A security talk by a robot" was accepted with no section and has a vector
    When the Reference "ref-7" is accepted and the section agent wakes
    Then the run ends "nothing" with the reason "below_threshold"
    And the Reference "ref-7" has no section

  Scenario: The Section proof reports how often the neighbours' majority matched the editor
    Given editors filed References "p1" to "p10" in "alpha#security" and the ten closest to each are the other editor-filed ones
    When the neighbour agreement of the placed References is measured
    Then the measured agreement is 10 of 10 overall and 10 of 10 at or above the 70% cut
