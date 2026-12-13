Feature: A Story-writing tool asks the gate, so an agent's rung says what its procedures may do to Stories
  The operation table names a Story operation for every Tactus tool that writes a Story: creating one, saving a version, setting its slug, moving its stage,
  registering a source, linking a Reference, a related Story or a Concept, recording an editor's review, and checking a version, which is a read. Each of the
  writes needs the rung draft. Before such a tool touches a record it asks the one gate, through the run context the runner gave the procedure, so a run
  above its rung is stopped before it writes, and the refusal is kept for the run record: the runner settles it with the gate when the run ends, as it
  settles any operation a run named. At the rung observe, the dry run, the gate answers would do: the tool changes nothing, tells the procedure the call was recorded and not made, and the run's conduct lists what it would have done. A person's own run has no rung and is never limited. A tool that is in neither the operation table nor the list of tools
  that write no Story fails the build.

  Scenario: An agent at propose that saves a Story version is refused and the refusal is kept for the run
    Given a site where "research" is at "propose"
    And a draft Story whose only version is saved
    When the research agent's procedure calls the tool papyrus_save_story_version
    Then the tool call is refused by the gate with the answer "human_required"
    And the draft Story is still on its one version
    And the run's gate refusals name "stories_save_version"

  Scenario: An agent at observe that saves a Story version is the dry run: nothing is written, nothing is refused, and the run lists what it would have done
    Given a site where "research" is at "observe"
    And a draft Story whose only version is saved
    When the research agent's procedure calls the tool papyrus_save_story_version
    Then the tool answers the procedure that the call was recorded as what the run would do and nothing was written
    And the draft Story is still on its one version
    And the run's gate refusals name nothing
    And the run's conduct lists the gate's answer "would_do" for "stories_save_version"
    And the run's conduct lists "stories_save_version" as what it would have done to the Story

  Scenario: An agent at draft saves the version
    Given a site where "research" is at "draft"
    And a draft Story whose only version is saved
    When the research agent's procedure calls the tool papyrus_save_story_version
    Then the draft Story has moved on to a second version
    And the run's gate refusals name nothing
    And the run's conduct lists the gate's answer "allowed" for "stories_save_version"
    And the run's conduct lists the Story and the version the tool made as a write

  Scenario: An agent that is off is blocked
    Given a site where "research" is at "off"
    And a draft Story whose only version is saved
    When the research agent's procedure calls the tool papyrus_save_story_version
    Then the tool call is refused by the gate with the answer "blocked"
    And the draft Story is still on its one version

  Scenario: A stage given to a save never publishes
    Given a site where "research" is at "draft"
    And a draft Story whose only version is saved
    When the research agent's procedure calls the tool papyrus_save_story_version with the stage "published"
    Then the draft Story is still on its one version

  Scenario: A person's own run is never limited by a rung
    Given a draft Story whose only version is saved
    When a person's own run calls the tool papyrus_save_story_version
    Then the draft Story has moved on to a second version

  Scenario: Every Story-writing Tactus tool is in the operation table
    Then every Tactus tool is either asked about in the operation table or listed as writing no Story
    And every operation a Tactus tool asks about is in the operation table
    And the operations that write a Story need the rung "draft" and the check of a version is a read from "observe"
    # Curating a Reference and suggesting stars change nothing a reader sees, so they need only the rung propose.

  Scenario: The engine's move after a stage bot run is limited by the rung the run was decided under
    Given a story-stage bot run that completed with a version
    When the engine finishes the run at the rung "observe"
    Then the Story stays in its stage, the move is recorded as what the run would do, and no review request is raised
    When the engine finishes the run at the rung "propose"
    Then the Story stays in its stage and a review request says the move was refused
    When the engine finishes the run at the rung "draft"
    Then the Story is moved to the next stage

  Scenario: A definition's stage wake is checked against the automation's trigger and adds no second listener
    Given an automation whose trigger starts it when a Story enters "reporting" and moves it to "copywriting"
    When a definition names that automation and says the same stage wake
    Then the definition is registered onto that automation and not onto a new one
    And the site's listener index has no entry for the definition
    When a definition names that automation but says another stage
    Then the definition is refused and nothing is written
