Feature: The star suggestion is a learned decision for each site and Story type, always made, with its track record beside it
  Different publications have different ideas of what a good Story is, and one publication has very different kinds of Story. The rating agent's suggestion (three
  stars, four stars, or a five-star candidate that a person decides) is therefore a Cyclotron decision for each site and each Story type, kept in the site's own bucket.
  Its guidance, in front of what it learns, is the publication's mission and policy, the site's writing guidelines (alignment with them is a key factor), then the quality
  rubric the site's people wrote for the type. It learns only from the star ratings people gave and the comments they left: an agent's rating and its own suggestions never
  teach it. The decided Story carries its Section's mission, policy, assignment guidance and kill criteria. A suggestion is always made. Beside it goes the type's track
  record, how often the decision agreed with held-out person ratings ("agreed with your ratings 7 of 10 times so far"), or "no track record yet" when no proof measured the
  type. A proof only measures: it never decides whether a suggestion is made. Agreement is reported for each star level and for each Section.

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

  Scenario: The writing guidelines stand between the doctrine and the rubric, and a change to them makes the track record out of date
    Given a site whose people rated 14 release Stories at each of 3, 4 and 5 stars
    And the site's quality rubric for "release" is "A release note names what changed."
    And the site's writing guidelines say "Say what happened, plainly."
    And the quality cyclotron of the type "release" was taught and proved
    Then the guidance reads the policy, then the writing guidelines, then the rubric
    When the site's people change the writing guidelines
    And the agent decides an unrated release Story
    Then the suggestion is 3 stars and its reason says the record was "measured before the quality rubric, writing guidelines, mission or policy changed"

  Scenario: With no proof a Story is still suggested for, and the suggestion says there is no track record yet
    Given a site whose people rated 14 release Stories at each of 3, 4 and 5 stars
    When the agent decides an unrated release Story
    Then the suggestion is 3 stars and its reason ends "no track record yet."

  Scenario: With a proof the suggestion carries how often the decision agreed with people, also as data
    Given a site whose people rated 14 release Stories at each of 3, 4 and 5 stars
    And the quality cyclotron of the type "release" was taught and proved
    When the agent decides unrated release Stories that read plain, STRONG, EXCEPTIONAL and UNSURE
    Then the suggestions are 3, 4, 5 and 3 stars, each with a reason that says "agreed with your ratings 42 of 42 times so far"
    And each suggestion carries the track record 42 of 42 from the proof "proof-a"

  Scenario: Each Story type has its own proof and store, and a type nobody rated is suggested for with no track record
    Given a site whose people rated 14 release Stories at each of 3, 4 and 5 stars
    And the quality cyclotron of the type "release" was taught and proved
    When the agent decides an unrated release Story and an unrated post Story
    Then the release Story has a track record and the post Story has "no track record yet"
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
