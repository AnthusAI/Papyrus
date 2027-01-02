@checklist-gate @related-content
Feature: Related content is measured from the Story's links, never marked
  Ryan (2026-12-15): "Almost all the stories that get published do not have sufficient other stories and references associated with them ... usually what happens is I have to
  kind of beg the agent to do that. Isn't that supposed to be one of the checklist steps?" It was, but a note or a skip closed it with nothing linked. Now the step "related_content"
  is proved from the stored relations: it is done when the Story has at least one linked Story (article or post) and at least one linked Reference (any role), and where the
  suggestions have no candidate of a kind that kind is met by itself. "At least one" is the floor, not a target. It cannot be marked done by hand. A skip with a reason is the
  exception: it stays allowed, and the status and the publish answer show that it was skipped and why. The suggestions are computed once when the draft exists and stored on
  the Story; References that match well are linked by themselves with the role see_also, and Stories never are, because a Story link needs its inline hyperlink in the copy.

  Scenario: Candidates and no links leave the step open and name what is missing and the commands
    Given a Story at the "review" stage
    And the suggestions name the Story "other-story" and the Reference "ref-1" with a match of 0.4
    And the Story's checklist exists
    Then the checklist item "related_content" is "open"
    When the full procedure view of the Story is read
    Then the procedure output has a hint for "related_content" saying "needs at least one linked Story"
    And the procedure output has a hint for "related_content" saying "papyrus stories references link story-1 --reference <id> --role see_also"

  Scenario: A kind with no candidate is met by itself and the evidence says so
    Given a Story at the "review" stage
    And the suggestions name nothing
    And the Story's checklist exists
    Then the checklist item "related_content" is "done"
    And the checklist item "related_content" has evidence naming "no Story to link was suggested, so none is required"

  Scenario: A well matching Reference is linked by itself as see_also and a Story never is
    Given a Story at the "review" stage
    And the suggestions name the Story "other-story" and the Reference "ref-1" with a match of 5.0
    And the Story's checklist exists
    Then the Story has the Reference "ref-1" linked with the role "see_also"
    And the Story has no Story linked
    And the checklist item "related_content" is "open"

  Scenario: The step cannot be marked done by hand
    Given a Story at the "review" stage
    And the suggestions name the Story "other-story" and the Reference "ref-1" with a match of 0.4
    And the Story's checklist exists
    When I run "stories steps complete" with "story-1 --step related_content --state done --note 'Linked one story.'"
    Then the procedure command was refused saying "cannot be marked done by hand"

  Scenario: A skip with a reason is allowed and shown in the status
    Given a Story at the "review" stage
    And the suggestions name the Story "other-story" and the Reference "ref-1" with a match of 0.4
    And the Story's checklist exists
    When I run "stories steps complete" with "story-1 --step related_content --state skipped --reason 'Nothing fits this one.'"
    Then the procedure command succeeded
    And the checklist item "related_content" is "skipped"
    When the full procedure view of the Story is read
    Then the procedure output mentions "skipped with a reason: related_content (Nothing fits this one.)"
