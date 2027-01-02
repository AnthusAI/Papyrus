@backend
Feature: A Story saved with a newsroom section's whole id lists in that section
  A stored Item.section is a newsroom section id, such as machines-on-machines#ai-safety, though older Stories hold the slug, ai-safety. A site names
  its sections by slug, so the projection names a Story's topic by the id's local part. A Story saved either way lists in the same section, and no
  section shows up under its raw id.

  Scenario: A section id and its slug are one topic
    Given a Story saved in section "machines-on-machines#ai-safety" and a Story saved in section "ai-safety"
    Then both Stories have the topic "ai-safety"
