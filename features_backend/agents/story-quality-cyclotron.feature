Feature: The star suggestion is a learned decision for each site and Story type, proven against people's ratings before it suggests
  Different publications have different ideas of what a good Story is, and one publication has very different kinds of Story. The rating agent's suggestion (three
  stars, four stars, or a five-star candidate that a person decides) is therefore a Cyclotron decision for each site and each Story type, kept in the site's own bucket.
  It starts from the quality rubric the site's people wrote for the type, in front of what it learns, and it learns only from the star ratings people gave and the
  comments they left: an agent's rating and its own suggestions never teach it. The decided Story carries its Section's mission, policy, assignment guidance and kill
  criteria. Before a type gets any suggestion a proof measures how often the decision agrees with held-out person ratings; a type with no proof, too few ratings, or
  a rubric that changed since gets no suggestion, and the run says why. Agreement is reported for each star level and for each Section.

  Scenario: Only the ratings of people teach, and only three, four and five stars
    Given a site whose people rated 2 release Stories at each of 3, 4 and 5 stars
    And an agent rated a release Story 5 stars and a person rated one 2 stars
    When the quality cyclotron of the type "release" is taught
    Then it was taught with 6 Stories and none of them is the agent's or the 2-star Story
    And each was taught as the stars the person gave

  Scenario: The comments people left are taught with the rating
    Given a site whose people rated 2 release Stories at each of 3, 4 and 5 stars
    And a person wrote the note "The sourcing is strong." on the release Story "release-1"
    When the quality cyclotron of the type "release" is taught
    Then the example for "release-1" carries the comment "The sourcing is strong."

  Scenario: Taught again it learns nothing twice, and a changed rating replaces what taught the old one
    Given a site whose people rated 2 release Stories at each of 3, 4 and 5 stars
    And the quality cyclotron of the type "release" was taught
    When a person changes the rating of "release-1" to 5 stars
    And the quality cyclotron of the type "release" is taught again
    Then 1 example was withdrawn and 1 added, and the example for "release-1" teaches five stars

  Scenario: A type with too few ratings is not yet provable, with the reason and no numbers
    Given a site whose people rated 1 release Stories at each of 3, 4 and 5 stars
    When the quality proof of the type "release" is run
    Then the proof says the type is not yet provable because "the proof needs at least 10"
    And the proof holds no agreement numbers
    And the decision model was never called

  Scenario: The proof reports agreement for each star level and each Section, and holds no Story text
    Given a site whose people rated 4 release Stories at each of 3, 4 and 5 stars, some in the Section "opinion"
    And a person wrote the note "A secret opinion." on the release Story "release-1"
    When the quality proof of the type "release" is run
    Then the proof measured 12 held-out ratings and the decision agreed with all 12
    And the proof reports agreement for the Sections "news" and "opinion"
    And no Story is decided by a cyclotron that was taught its own rating
    And the proof holds no Story text, comment or name

  Scenario: The site's rubric stands in front of what is learned, and the decided Story carries its Section's guidance
    Given a site whose people rated 4 release Stories at each of 3, 4 and 5 stars
    And the site's quality rubric for "release" is "A release note names what changed."
    When the quality proof of the type "release" is run
    Then every request carried the rubric ahead of "Supplementary learned criteria:"
    And every decided Story carried the Section's mission, policy, assignment guidance and kill criteria

  Scenario: Without a proof a Story gets no suggestion and the reason says what to run
    Given a site whose people rated 14 release Stories at each of 3, 4 and 5 stars
    And the quality cyclotron of the type "release" was taught
    When the agent decides an unrated release Story with no proof stored
    Then there is no suggestion because "no_proof"
    And the reason says to run "stories quality prove --type release"

  Scenario: With a proof and a taught store the agent suggests stars, with the reason, and only when sure enough
    Given a site whose people rated 14 release Stories at each of 3, 4 and 5 stars
    And the quality cyclotron of the type "release" was taught and proved
    When the agent decides unrated release Stories that read plain, STRONG, EXCEPTIONAL and UNSURE
    Then the suggestions are 3, 4 and 5 stars, each with a reason that names the proof
    And there is no suggestion for the unsure Story because "below_threshold"

  Scenario: A changed rubric makes the proof stale until the type is proved again
    Given a site whose people rated 14 release Stories at each of 3, 4 and 5 stars
    And the site's quality rubric for "release" is "A release note names what changed."
    And the quality cyclotron of the type "release" was taught and proved
    When the site's people change the quality rubric for "release"
    And the agent decides an unrated release Story
    Then there is no suggestion because "stale_proof"

  Scenario: Each Story type has its own proof and store, and a type nobody rated is never guessed at
    Given a site whose people rated 14 release Stories at each of 3, 4 and 5 stars
    And the quality cyclotron of the type "release" was taught and proved
    When the agent decides an unrated release Story and an unrated post Story
    Then the release Story has a suggestion and the post Story has none because "no_proof"
    And the proof and the store of "release" are in the site's own bucket under the type's own folder

  Scenario: A run that may not write keeps nothing, and one that may saves the store for the next rating to review
    Given a site whose people rated 14 release Stories at each of 3, 4 and 5 stars
    And the quality cyclotron of the type "release" was taught and proved
    When the agent decides an unrated release Story without the right to write
    Then the type's stored cyclotron is unchanged
    When the agent decides an unrated release Story with the right to write
    Then the type's stored cyclotron is saved and its claim was held and released

  Scenario: Each decision's calls are reported to the run under the agent's tier
    Given a site whose people rated 14 release Stories at each of 3, 4 and 5 stars
    And the quality cyclotron of the type "release" was taught and proved
    When the agent decides an unrated release Story
    Then the run is told of 1 model call at the tier "bulk"
