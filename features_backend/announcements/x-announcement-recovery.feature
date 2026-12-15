Feature: An X announcement that did not go for a reason in our own code is looked at again once the code is fixed
  Three things stopped Stories that qualified for X from being posted, and none of them changed the Story. A new Story's page is not in the sitemap when the announce agent first
  wakes for it, so its link cannot be named, and nothing changes on the Story when the page appears, so no wake ever came again: the run now asks to be woken again in a few minutes.
  The facts check took the first word of a sentence, capitalised only by its place, for a name the Story must contain ("Paying for accuracy helped only a little." against a Story that says
  "paid"), so a true sentence blocked the post. And a draft blocked by a check stayed blocked after the check was fixed, because it was looked at again only when the Story, the guidelines
  or the site's address changed: the checks that judged a Delivery are now one of its recorded inputs, so the next wake for its Story judges it again under the checks the code has now
  (papyrus procedures wake announce --subject <story>). Nothing sweeps and nothing is tried in a loop.

  Background:
    Given a site whose quality floor is 3 stars
    And an X account "mom" is connected to the site
    And the announce agent may act without a person's release
    And the site announces Articles rated 5 stars, in Dry run

  Scenario: A Story whose page has no address yet makes the run ask to be woken again
    Given the announce agent was not given the site's URL settings
    When a 5-star Article is published
    Then nothing is drafted for X
    And the wake asks to be woken again

  Scenario: A sentence that only opens with a capital is not taken for a name
    Given the model drafts "Quietly, a system can keep a secret from itself."
    When a 5-star Article is published
    Then the X Delivery reads "Dry run: not sent"

  Scenario: A draft blocked by a check is drafted again after the check was fixed, once
    Given the model drafts "The first proof ever that a system can keep a secret."
    And a 5-star Article is published
    And the model now drafts "A look at whether a system can keep a secret from itself."
    When the checks are fixed and the announce agent wakes for the Article
    Then the model was asked for two drafts
    And the X Delivery reads "Dry run: not sent"

  Scenario: A draft blocked by a check is left alone when the checks are the same
    Given the model drafts "The first proof ever that a system can keep a secret."
    And a 5-star Article is published
    When the announce agent wakes for the Article
    Then the model was asked for one draft
