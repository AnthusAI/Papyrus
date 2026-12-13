Feature: An accepted Reference is given its Section by its site's own cyclotron, once, woken by the accept, the same way on every site
  Ryan's rule (2026-12-12): this is shared engine logic, not per-site code. One agent, the section agent, listens to the Reference change feed's accepted change
  on every site. The wake names one Reference. The run decides it once with the site cyclotron's section selector and, when the site's rung lets the agent write
  and the selector's confidence is at or above the threshold learned from the site's approved Section proof, sets the Section through the automatic lane. A site has
  only configuration and data: its Sections, its rung, its proof and its taught store, found in its own bucket under its tenant. A site that lacks one of them gets a
  run that ends nothing and says which. A Section a person set or cleared is never changed. Everything here is synthetic: an in-memory data client, a scripted decision
  model and a local folder for the bucket.

  Background:
    Given a site "alpha" whose Sections are Security, Music and Art, with a taught cyclotron and an approved Section proof

  Scenario: Accepting a Reference wakes the section agent, which sets the Section the selector is sure of
    Given the site lets the section agent write at the rung "publish_soft"
    And Reference "ref-a" titled "Clearly a security exploit walkthrough" was accepted with no section
    When the Reference "ref-a" is accepted and the section agent wakes
    Then the run ends "acted" with the reason "set"
    And the Reference "ref-a" is in the section "alpha#security"
    And the section of "ref-a" was set by the machine, naming the selector decision and the learned threshold

  Scenario: Below the observe rung nothing is written and the run says what it would set
    Given the site lets the section agent write at the rung "observe"
    And Reference "ref-b" titled "Clearly a security exploit walkthrough" was accepted with no section
    When the Reference "ref-b" is accepted and the section agent wakes
    Then the run ends "acted" with the reason "proposed"
    And the Reference "ref-b" has no section
    And the selector's decision about "ref-b" was not recorded

  Scenario: A Reference the selector is unsure about keeps no Section
    Given the site lets the section agent write at the rung "publish_soft"
    And Reference "ref-c" titled "A music performance by a robot" was accepted with no section
    When the Reference "ref-c" is accepted and the section agent wakes
    Then the run ends "nothing" with the reason "below_threshold"
    And the Reference "ref-c" has no section

  Scenario: A Section a person set is never changed
    Given the site lets the section agent write at the rung "publish_soft"
    And Reference "ref-d" titled "Clearly a security talk" was accepted and a person put it in "alpha#art"
    When the Reference "ref-d" is accepted and the section agent wakes
    Then the run ends "nothing" with the reason "person_owns_section"
    And the Reference "ref-d" is in the section "alpha#art"
    And the section selector was not asked

  Scenario: A person's clear sticks
    Given the site lets the section agent write at the rung "publish_soft"
    And Reference "ref-e" titled "Clearly a security talk" was accepted and a person cleared its section
    When the Reference "ref-e" is accepted and the section agent wakes
    Then the run ends "nothing" with the reason "person_owns_section"
    And the Reference "ref-e" has no section

  Scenario: The same wake again decides nothing new
    Given the site lets the section agent write at the rung "publish_soft"
    And Reference "ref-f" titled "Clearly a security exploit walkthrough" was accepted with no section
    When the Reference "ref-f" is accepted and the section agent wakes
    And the Reference "ref-f" is accepted and the section agent wakes again
    Then the run ends "nothing" with the reason "unchanged"
    And the Reference "ref-f" is in the section "alpha#security"
    And the selector was asked about "ref-f" once

  Scenario: The run does no work that grows with the number of References
    Given the site lets the section agent write at the rung "publish_soft"
    And 30 other accepted References that nobody has given a Section
    And Reference "ref-g" titled "Clearly a security exploit walkthrough" was accepted with no section
    When the Reference "ref-g" is accepted and the section agent wakes
    Then the Reference "ref-g" is in the section "alpha#security"
    And no other Reference was read, decided or changed

  Scenario: A site with no approved Section proof is told so, and nothing is set
    Given the site lets the section agent write at the rung "publish_soft"
    And the site's bucket holds no approved Section proof
    And Reference "ref-h" titled "Clearly a security exploit walkthrough" was accepted with no section
    When the Reference "ref-h" is accepted and the section agent wakes
    Then the run ends "nothing" with the reason "no_learned_threshold"
    And the run says there is no approved Section proof
    And the section selector was not asked
    And the Reference "ref-h" has no section

  Scenario: A site whose cyclotron was never taught is told so
    Given the site lets the section agent write at the rung "publish_soft"
    And the site's cyclotron has never been taught
    And Reference "ref-i" titled "Clearly a security exploit walkthrough" was accepted with no section
    When the Reference "ref-i" is accepted and the section agent wakes
    Then the run ends "nothing" with the reason "no_store"
    And the section selector was not asked

  Scenario: A site whose Sections changed since the cyclotron was taught is told so
    Given the site lets the section agent write at the rung "publish_soft"
    And the site has since added a Section "Gaming"
    And Reference "ref-j" titled "Clearly a security exploit walkthrough" was accepted with no section
    When the Reference "ref-j" is accepted and the section agent wakes
    Then the run ends "nothing" with the reason "store_out_of_date"
    And the section selector was not asked

  Scenario: Another site runs the same engine with only its own data
    Given a second site "beta" whose Sections are Security, Music and Art, with a taught cyclotron and an approved Section proof
    And the site "beta" lets the section agent write at the rung "publish_soft"
    And Reference "ref-k" titled "Clearly a music recital" was accepted on the site "beta" with no section
    When the Reference "ref-k" is accepted on the site "beta" and the section agent wakes
    Then on the site "beta" the Reference "ref-k" is in the section "beta#music"
    And the site "beta" keeps its cyclotron and proof under its own tenant in its own bucket

  Scenario: Every site's section agent is woken by an accepted Reference and nothing else
    Then the core section definition listens for the accepted change of a Reference and has no schedule
    And an accepted Reference on any site is a wake for the section agent
