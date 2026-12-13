Feature: An agent illustrates a ruling Story with the picture toolchain, held to its rung and to the picture licensing rules
  Distinctive Mark's ruling Stories have an Illustrate step that only a stored cover closes. Tactus tools give an agent that toolchain: read the site's picture guidance
  (the style profile and the design system's figure guide), find stock pictures or generate one, record credit, licence and alt text, and apply the picture as the
  Story's cover. The tools run the same operation handlers as the commands and the hosted tools (image_search, image_generate, image_candidate_add, image_select,
  image_apply), and ask the one gate for them first: each of these writes needs the rung draft, and a read of the guidance or a search needs observe. A picture from
  outside is never applied without its credit and its licence. An agent's cover is a draft version, unreviewed; the site's imageReview setting says whether that holds the Story back from publishing (before_publish: it does, until a person looks; after_the_fact: it does not, and a person looks later). The tools never publish themselves. Specs use a fake provider.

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
    And the result says the site reviews after the fact and the cover does not hold the Story back
    And publishing the Story is not held by the cover

  Scenario: A site that reviews pictures before publishing gets a draft cover that holds the Story until a person looks
    Given an image publication "ours" whose guidelines approve spending on "gpt-image-2.5-flare"
    And the publication's image guidelines say pictures are reviewed "before_publish"
    And a Story "story-1" in each publication
    And a fake image provider
    And a site where "illustrate" is at "draft"
    When the illustrate agent generates a "cover" picture of type "cover-illustration" for the Story "story-1" with the brief "A locked filing cabinet"
    And the illustrate agent chooses the generated picture as the cover with the alt text "A steel filing cabinet with a heavy padlock, alone in a bare grey room."
    Then the Story got a cover and a new version
    And the cover is unreviewed
    And the result says the site reviews before publishing and the cover is a draft
    And publishing the Story is held by the cover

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

  Scenario: An agent at observe is on the dry run: nothing is made or applied and the run lists what it would have done
    Given an image publication "ours" whose guidelines approve spending on "gpt-image-2.5-flare"
    And a Story "story-1" in each publication
    And a fake image provider
    And a site where "illustrate" is at "observe"
    When the illustrate agent generates a "cover" picture of type "cover-illustration" for the Story "story-1" with the brief "A locked filing cabinet"
    Then the picture tool answers that the call was recorded as what the run would do and nothing was done
    And the provider was not called
    And the run's picture gate refusals name nothing
    When the illustrate agent chooses the stock picture at "https://images.example/a.jpg" credited to "Photo: A. Person" with the licence "CC BY 4.0"
    Then the picture tool answers that the call was recorded as what the run would do and nothing was done
    And the Story has no new version

  Scenario: An agent above its rung is stopped before it makes or applies anything
    Given an image publication "ours" whose guidelines approve spending on "gpt-image-2.5-flare"
    And a Story "story-1" in each publication
    And a fake image provider
    And a site where "illustrate" is at "propose"
    When the illustrate agent generates a "cover" picture of type "cover-illustration" for the Story "story-1" with the brief "A locked filing cabinet"
    Then the picture tool call is refused by the gate with the answer "human_required"
    And the provider was not called
    And the run's picture gate refusals name "image_generate"
    When the illustrate agent chooses the stock picture at "https://images.example/a.jpg" credited to "Photo: A. Person" with the licence "CC BY 4.0"
    Then the picture tool call is refused by the gate with the answer "human_required"
    And the Story has no new version
