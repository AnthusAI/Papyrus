Feature: A Concept page's body is its index, and a layout-only change keeps its review
  A Concept's wiki page puts the index of its Stories and References first, then the Concepts it is mentioned with, then its trend. Pages of every other kind keep the
  body they have. A page that is already live carries a review stamp that attests its words. When the sync only changes the layout of such a page, the words are the
  same, so the new version keeps the stamp and the publish command that is asked to keep stamps puts it live still reading "Reviewed by" the person who reviewed it. A
  page whose description changed is not a layout change: it loses the stamp and is stamped as the publish command says.

  Background:
    Given a publication with a maker "Acme Loom" and a concept "Human oversight" in its graph

  Scenario: A Concept page is an index and a maker page keeps its body
    When the wiki sync is applied
    Then the page of "Human oversight" has its index first, then its neighbourhood and then its trend, and no Related coverage list
    And the page of "Acme Loom" keeps its trend, neighbourhood and Related coverage list

  Scenario: A page's title is its front matter and its body has no heading
    When the wiki sync is applied
    Then the page of "Human oversight" has the title "Human oversight" in its front matter and no heading in its body
    And the page of "Acme Loom" has the title "Acme Loom" in its front matter and no heading in its body

  Scenario: A layout-only change keeps the review and a dry run says how many pages it concerns
    Given the wiki is live with the Concept page reviewed by "Ada Reader" and an older layout
    When the wiki sync runs as a dry run
    Then it says "layout-only: 1" and writes nothing
    When the wiki sync is applied
    And the pending revisions are published asking to keep stamps
    Then the live Concept page has the new layout and is still reviewed by "Ada Reader"
    And a second wiki sync plans no layout-only page

  Scenario: A changed description is not a layout-only change
    Given the wiki is live with the Concept page reviewed by "Ada Reader" and an older layout
    And the description of "Human oversight" is changed
    When the wiki sync runs as a dry run
    Then it says "layout-only: 0" and writes nothing
    When the wiki sync is applied
    And the pending revisions are published asking to keep stamps
    Then the live Concept page is stamped as an AI edit and not as reviewed by "Ada Reader"
