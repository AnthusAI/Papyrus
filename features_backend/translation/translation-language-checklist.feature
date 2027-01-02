@checklist-gate
Feature: Each language of a Story has its own checklist, and publishing a translation checks it
  A translation is a Story lineage of its own (`<story>--<language>`), and it has its own checklist rows beside the English Story's. Its template is
  translate, faithfulness, copy edit, human review and publish. Rating and the cover belong to the original (one rating serves every language), so they
  are not rows of the translation. The translation run that saves a version, a person's imported copy and a person's correction each write the rows they
  can prove: translate, faithfulness and copy edit are recorded for that version, done where the run's records say so. Human review is a person's step.
  It is required where the site's procedure requires the review of readers (`review_people`), which the default procedure does, and a site that makes
  that review optional does not ask for it on a translation either. A review is done against one version of the translation: a new translation run or an imported copy (a rewrite) afterwards drops it, but a person's small correction keeps it (Ryan, 2026-12-15: "we should be able to make little tweaks to articles without redoing the whole entire checklist").
  Publishing a translation checks the checklist of the lineage being published, at its current version, and refuses with `checklist-open` naming each open
  step and the command that closes it, the same refusal a Story gets. Nothing publishes a translation by itself while a required step is open, so an
  automatic translation stays a ready draft until a person has reviewed it. A translation that has no rows at all (one saved before language checklists)
  is refused the same way. No translation is held: a run ends only when the translator agent declared the translation done, so the faithfulness step is done
  for every translation a run saved, whatever the agent had to fix or dismiss on the way (the dismissals and their reasons are in the provenance); finished copy a person
  imported with an error finding left keeps that step open until the person fixes the copy or records the step skipped with a reason. Everything here is synthetic: the models are scripted and nothing reaches a network.

  Background:
    Given the published English Story "story-waymo" version 3 in the Machines on Machines newsroom
    And a scripted translator, judge and agent for "es-419"
    And an editor asked for the "es-419" translation of "story-waymo"
    And the English Story is served by a site that publishes Spanish under "es"

  Scenario: A clean translation's run records the language's steps and leaves the review of a person open
    Given the translation run for "es-419" has finished
    Then the translation's checklist item "translate" is "done"
    And the translation's checklist item "translate" was changed by the system "Automatically, from the translation's records"
    And the translation's checklist item "faithfulness" is "done"
    And the translation's checklist item "copy_edit" is "done"
    And the translation's checklist item "human_review" is "open"
    And the translation's checklist item "publish" is "open"
    And the translation's checklist has no item for "rated" or "illustration"

  Scenario: A clean translation is refused until a person has reviewed it
    Given the translation run for "es-419" has finished
    When a person publishes the translation
    Then publishing is refused as "checklist-open" naming "Reviewed by a person (human_review)"
    And publishing is refused naming the command "papyrus stories steps complete story-waymo--es-419"
    And the translation is still a ready draft
    And no Spanish page is served

  Scenario: A person's review lets a clean translation publish
    Given the translation run for "es-419" has finished
    When a person records the review of the translation with the note "Read it against the English; it reads naturally"
    And a person publishes the translation
    Then the translation is published as "story-waymo--es-419" at "es/articles/bajan-los-choques-de-waymo/index.html"
    And the translation's checklist item "human_review" is "done"
    And the translation's checklist item "publish" is "done"

  Scenario: An automatic publish of a clean translation is refused and leaves a ready draft
    Given the translation run for "es-419" has finished
    When an automation publishes the translation
    Then publishing is refused as "checklist-open" naming "human_review"
    And the translation is still a ready draft
    And no Spanish page is served
    When a person records the review of the translation with the note "Read it against the English; it reads naturally"
    And a person publishes the translation
    Then the translation is published as "story-waymo--es-419" at "es/articles/bajan-los-choques-de-waymo/index.html"

  Scenario: A site that makes the review of readers optional does not ask for it on a translation
    Given the site does not require a person's review of its translations
    And the translation run for "es-419" has finished
    When a person publishes the translation
    Then the translation is published as "story-waymo--es-419" at "es/articles/bajan-los-choques-de-waymo/index.html"
    And the translation's checklist item "human_review" is "open"

  Scenario: A site that says its translations need no person's review publishes them on the run's checks, though originals still need one
    Given the site requires its readers' review of an original but says its translations need no person's review
    And the translation run for "es-419" has finished
    When a person publishes the translation
    Then the translation is published as "story-waymo--es-419" at "es/articles/bajan-los-choques-de-waymo/index.html"
    And the translation's checklist item "human_review" is "open"

  Scenario: A translation the agent had to fix records every step of the run done and still needs a person's review
    Given the translator writes "varias ciudades" where the English says "12 cities"
    And the agent restores the number when the finding comes back
    And the translation run for "es-419" has finished
    Then the translation's checklist item "translate" is "done"
    And the translation's checklist item "faithfulness" is "done"
    And the translation's checklist item "copy_edit" is "done"
    When a person publishes the translation
    Then publishing is refused as "checklist-open" naming "human_review"
    When a person records the review of the translation with the note "The number was fixed by the agent and checked"
    And a person publishes the translation
    Then the translation is published as "story-waymo--es-419" at "es/articles/bajan-los-choques-de-waymo/index.html"

  Scenario: A review recorded for an earlier version still counts after a small correction
    Given the translation run for "es-419" has finished
    And a person records the review of the translation with the note "Read it against the English; it reads naturally"
    When a person named "Pat Editor" corrects "abarca" to "cubre" in the "es-419" translation because "the verb reads better"
    Then the translation's checklist item "translate" is "done" for version 2
    And the translation's checklist item "copy_edit" is "done" for version 2
    And the translation's checklist item "human_review" is "done"
    When a person publishes the translation
    Then the translation is published as "story-waymo--es-419" at "es/articles/bajan-los-choques-de-waymo/index.html"

  Scenario: Finished copy a person imported gets its own rows and waits for a person's review
    Given the translation run for "es-419" has finished
    And a person records the review of the translation with the note "Read the machine's version"
    And finished Spanish copy for "story-waymo" written for the "es-419" edition
    And the copy has no picture, as the English page of this site has none
    When "Ana Writer" imports the copy as the "es-419" translation of "story-waymo" because "Beijing draft, reviewed by the Madrid editors"
    Then the import is saved
    And the translation's checklist item "translate" is "done"
    And the translation's checklist item "translate" has evidence naming "written by Ana Writer"
    And the translation's checklist item "copy_edit" is "done" for version 2
    When a person publishes the translation
    Then publishing is refused as "checklist-open" naming "done for version 1, this is version 2"

  Scenario: A translation saved before language checklists has no rows and is refused naming its required steps
    Given the translation run for "es-419" has finished
    And the translation's checklist rows are removed, as for a translation saved before language checklists
    When a person publishes the translation
    Then publishing is refused as "checklist-open" naming "Translated (translate)"
    And publishing is refused naming the command "papyrus stories steps complete story-waymo--es-419"

  Scenario: A person marks a step of the translation's own checklist from the command line
    Given the translation run for "es-419" has finished
    When a person marks the translation's step "human_review" done with the note "Read it against the English; it reads naturally"
    Then the translation's checklist item "human_review" is "done"
    And the translation's checklist item "human_review" was changed by the person "An Editor"

  Scenario: An agent signed in as an editor closes every step of a translation's checklist, then publishes
    Given the translation run for "es-419" has finished
    And the translation's checklist rows are removed, as for a translation saved before language checklists
    When an agent marks the translation's step "translate" done with the note "Checked against the English; no correction needed"
    And an agent marks the translation's step "faithfulness" done with the note "Numbers, names and quotes match the original"
    And an agent marks the translation's step "copy_edit" skipped because "Read in Spanish; nothing to edit"
    And an agent marks the translation's step "human_review" done with the note "Read it against the English; it reads naturally"
    Then the step change is accepted
    And the translation's checklist item "translate" is "done"
    And the translation's checklist item "translate" was changed by the agent "AI agent"
    And the translation's checklist item "faithfulness" is "done"
    And the translation's checklist item "copy_edit" is "skipped"
    And the translation's checklist item "human_review" is "done"
    When a person publishes the translation
    Then the translation is published as "story-waymo--es-419" at "es/articles/bajan-los-choques-de-waymo/index.html"

  Scenario: A step the original has and the language checklist does not is refused, naming the language's steps
    Given the translation run for "es-419" has finished
    When an agent marks the translation's step "research" done with the note "x"
    Then the step change is refused naming "translate, faithfulness, copy_edit, human_review, publish"

  Scenario: A step needs the same words on a translation as on a Story: a reason to skip or set aside, and a note to review
    Given the translation run for "es-419" has finished
    When an agent marks the translation's step "translate" not applicable because "Independently written in Spanish, not translated"
    Then the step change is accepted
    And the translation's checklist item "translate" is "not_applicable"
    When an agent marks the translation's step "human_review" done with no note
    Then the step change is refused naming "needs a short findings note"

  Scenario: A small correction to a live translation is published without its review again
    Given the translation run for "es-419" has finished
    And a person records the review of the translation with the note "Read it against the English; it reads naturally"
    And a person publishes the translation
    When a person named "Pat Editor" corrects "abarca" to "cubre" in the "es-419" translation because "the verb reads better"
    And a person publishes the translation
    Then the translation is published as "story-waymo--es-419" at "es/articles/bajan-los-choques-de-waymo/index.html"
    And the translation's checklist item "copy_edit" is "done" for version 2

  Scenario: A review an agent recorded also survives a small correction
    Given the translation run for "es-419" has finished
    And an agent marks the translation's step "human_review" done with the note "Read it against the English; it reads naturally"
    When a person named "Pat Editor" corrects "abarca" to "cubre" in the "es-419" translation because "the verb reads better"
    And a person publishes the translation
    Then the translation is published as "story-waymo--es-419" at "es/articles/bajan-los-choques-de-waymo/index.html"
