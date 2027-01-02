Feature: A Delivery blocked because its link could not be checked is checked again when the site's address changes
  The link check that runs just before an X post is handed over depends on the site's own configuration: the public address the Story's link is built on. When that address
  is missing or wrong the check fails and the Delivery is blocked with the reason "link or share image could not be verified". That is not a fault of the words, so nothing about
  the Story or the guidelines changes when the owner fixes the address, and the Delivery used to stay blocked for good. The site address is now one of the inputs recorded with the
  Delivery: the address the check ran under is written when the check blocks it. The next time the announce agent wakes for that Story, a changed or fixed address counts as a
  changed input: the Delivery goes back to ready and due, and the send step that follows the wake runs the check again, as a new attempt that keeps the earlier one in its log.
  Nothing sweeps for blocked Deliveries and nothing reads every Delivery: only a wake for the Story looks at its own Delivery. A wake with the address as it was, or while announcements
  are paused or off, does nothing, so a block is never tried in a loop and an old blocked Delivery whose Story never wakes stays blocked.

  Background:
    Given a site whose quality floor is 3 stars
    And an X account "mom" is connected to the site
    And the announce agent may act without a person's release
    And the site announces Articles rated 5 stars, in Dry run
    And the mode is On

  Scenario: A fixed site address makes the next wake check the link again
    Given a 5-star Article is published
    And the deliver side sends the X Delivery while the site's public address is not set
    When the site's public address is fixed and the announce agent wakes for the Article
    Then the X Delivery is ready and due again
    And the X Delivery keeps its first attempt in the log
    And exactly 1 attempt is recorded

  Scenario: Words that link an address the site no longer names the Story at are drafted again with the right link
    Given a 5-star Article is published
    And the X Delivery was blocked at send time by a link check that recorded no address
    And the Delivery's words link the Story at its old address "/old/address.html"
    When the announce agent wakes for the Article
    Then the X Delivery's words link the Story at the address the site names it at now
    And the X Delivery is ready and due again

  Scenario: Locked words are never rewritten by the machine, even for a link
    Given a 5-star Article is published
    And the deliver side sends the X Delivery and the link check refuses it for the Story's own page
    And the Delivery's words link the Story at its old address "/old/address.html"
    When the announce agent wakes for the Article
    Then the X Delivery is still blocked because the link could not be verified

  Scenario: The address the check ran under is recorded with the Delivery's inputs
    Given a 5-star Article is published
    When the deliver side sends the X Delivery while the site's public address is not set
    Then the X Delivery records that the check ran with no site address among its inputs

  Scenario: Nothing checks a blocked Delivery by itself when the address is fixed
    Given a 5-star Article is published
    And the deliver side sends the X Delivery while the site's public address is not set
    When the site's public address is fixed
    Then the X Delivery is still blocked because the link could not be verified

  Scenario: A wake with the address as it was does nothing
    Given a 5-star Article is published
    And the deliver side sends the X Delivery and the link check refuses it for the Story's own page
    When the announce agent wakes for the Article
    Then the X Delivery is still blocked because the link could not be verified
    And exactly 1 attempt is recorded

  Scenario: A Delivery blocked before the address was recorded is checked at its next wake
    Given a 5-star Article is published
    And the X Delivery was blocked at send time by a link check that recorded no address
    When the announce agent wakes for the Article
    Then the X Delivery is ready and due again

  Scenario: While announcements are paused a wake leaves the blocked Delivery alone
    Given a 5-star Article is published
    And the deliver side sends the X Delivery while the site's public address is not set
    And announcements are paused
    When the site's public address is fixed and the announce agent wakes for the Article
    Then the X Delivery is still blocked because the link could not be verified

  Scenario: A Story that does not wake is never checked again
    Given a 5-star Article is published
    And the deliver side sends the X Delivery while the site's public address is not set
    When the site's public address is fixed
    And another Article is published and the announce agent wakes for it
    Then the first Article's X Delivery is still blocked because the link could not be verified

  Scenario: A Story with no share image of its own is not posted, because the post would carry no picture and no link preview
    Given a 5-star Article is published
    And the Article's page declares no share picture
    When the deliver side sends the X Delivery with that page
    Then nothing was handed to the X channel
    And the X Delivery reads "Blocked: link or share image could not be verified: the Story's page declares no share image, so the post would go out with no picture and no link preview. Add a picture to the Story (a cover or an illustration in its body), publish it, and the post is checked again. Nothing was sent."
