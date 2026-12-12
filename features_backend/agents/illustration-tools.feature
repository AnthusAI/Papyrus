Feature: An agent illustrates a ruling Story with the picture toolchain, held to its rung and to the picture licensing rules
  Distinctive Mark's ruling Stories have an Illustrate step that only a stored cover closes. Tactus tools give an agent that toolchain: read the site's picture guidance
  (the style profile and the design system's figure guide), find stock pictures or generate one, record credit, licence and alt text, and apply the picture as the
  Story's cover. The tools run the same operation handlers as the commands and the hosted tools (image_search, image_generate, image_candidate_add, image_select,
  image_apply), and ask the one gate for them first: each of these writes needs the rung draft, and a read of the guidance or a search needs observe. A picture from
  outside is never applied without its credit and its licence. An agent's cover is a draft version, unreviewed, and nothing is ever published. Specs use a fake provider.

  Scenario: An agent at draft illustrates a ruling Story from guidance to cover
    Given an image publication "ours" whose guidelines approve spending on "gpt-image-2.5-flare"
    And a Story "story-1" in each publication
    And a fake image provider
    And a site where "illustrate" is at "draft"
    When the illustrate agent reads the picture guidance for the Story "story-1"
    Then the guidance names the image types the style allows
    When the illustrate agent generates a "cover" picture of type "cover-illustration" for the Story "story-1" with the brief "A locked filing cabinet"
    And the illustrate agent chooses the generated picture as the cover with the alt text "A steel filing cabinet with a heavy padlock, alone in a bare grey room."
    Then the Story got a cover and a new version
    And the cover is unreviewed
    And the run's picture gate refusals name nothing

  Scenario: A picture from outside without its licence is refused and nothing changes
    Given an image publication "ours" whose guidelines approve spending on "gpt-image-2.5-flare"
    And a Story "story-1" in each publication
    And a site where "illustrate" is at "draft"
    When the illustrate agent chooses the stock picture at "https://images.example/a.jpg" credited to "Photo: A. Person" with no licence
    Then the choice is refused because it has no licence
    And the Story has no new version
    When the illustrate agent chooses the stock picture at "https://images.example/a.jpg" with a licence and no credit
    Then the choice is refused because it has no credit
    And the Story has no new version

  Scenario: An agent above its rung is stopped before it makes or applies anything
    Given an image publication "ours" whose guidelines approve spending on "gpt-image-2.5-flare"
    And a Story "story-1" in each publication
    And a fake image provider
    And a site where "illustrate" is at "observe"
    When the illustrate agent generates a "cover" picture of type "cover-illustration" for the Story "story-1" with the brief "A locked filing cabinet"
    Then the picture tool call is refused by the gate with the answer "human_required"
    And the provider was not called
    And the run's picture gate refusals name "image_generate"
    When the illustrate agent chooses the stock picture at "https://images.example/a.jpg" credited to "Photo: A. Person" with the licence "CC BY 4.0"
    Then the picture tool call is refused by the gate with the answer "human_required"
    And the Story has no new version
