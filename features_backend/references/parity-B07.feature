Feature: Reference titles that are web addresses are repaired on the caller's own sign-in
  The repair-titles command of work item B07 runs from the command line and the hosted tools through the site's own correctReferenceCapture mutation, with no AWS call. It
  reads a page only through the safe fetch, and a hosted call is bounded. The repair needs no server door. The item's other verbs have features of their own: previews in
  parity-B07-previews.feature, thumbnails in parity-B07-thumbnails.feature and handled submissions in parity-B07-door.feature.

  Scenario: The preview answers the same on both surfaces and writes nothing
    Given a B07 site with one Reference titled by its address and a stored title for it
    When a B07 editor previews the title repair from the command line and from the hosted tools
    Then both B07 answers are the same and mention "would_set"
    And the B07 site recorded no title

  Scenario: An editor records the stored title and the record names the person
    Given a B07 site with one Reference titled by its address and a stored title for it
    When a B07 editor writes the title repair from the hosted tools
    Then the B07 site recorded the title "A stored title" for "ref-1"
    And the B07 audit record names "ed@example.test"

  Scenario: A hosted call that reads pages is bounded
    Given a B07 site with one Reference titled by its address and a stored title for it
    When a B07 editor writes the title repair from the hosted tools reading pages for 11 References
    Then the B07 call is refused mentioning "at most 10"
    And the B07 site recorded no title
