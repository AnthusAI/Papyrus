Feature: Walkthrough: announced right away, then massaged, and the next one is better for it
  A Story goes live and is announced at once with nobody asked. A person who does not like how it read writes how it should have read: nothing is sent again, and once they say how far
  their words reach, the drafter has them beside it the next time it writes and says so. A post that was wrong, and not merely dull, is corrected, which is another thing: the old post
  comes down and the corrected one goes up. What the drafter learned from a person can be turned off. An agent that turns such examples into guideline files by itself is not built
  (PPY-a7174b), so nothing here claims it. X and the model are stand-ins; nothing is posted.

  Background:
    Given a site whose quality floor is 3 stars
    And an X account "mom" is connected to the site
    And the announce agent may act without a person's release
    And the site announces Articles rated 5 stars with a budget of $10.00, in Dry run
    And the mode is On
    And the model drafts "A look at non-interference."
    And a 5-star Article is published
    And the X Delivery was sent and Caducus posted it for $0.20

  Scenario: A person writes how it should have read, and the next post follows it
    When the person "ellie" says the last X post should have read "A secret kept from itself." and that it reaches the "channel", because "Lead with the finding, not the title."
    Then the X Delivery reads "Sent"
    And exactly one event was handed to the X channel under the Delivery's first attempt id
    Given the model now drafts "Keep a secret from itself."
    When a second 5-star Article is published
    Then the model was told the person's version "A secret kept from itself."
    And the model was told the reason "Lead with the finding, not the title."
    And the draft of the second Article lists the first Article's Delivery among the examples it read
    And explaining the second Article's X Delivery names the example as "active" for the "channel"

  Scenario: Nobody acts, and the next post is drafted from the site's guidelines alone
    When a second 5-star Article is published
    Then the model was told no earlier drafts a person rewrote
    And explaining the X Delivery lists 0 examples

  Scenario: Words a person keeps to that one post teach nothing
    When the person "ellie" says the last X post should have read "A secret kept from itself." and that it reaches the "this_one", because "Only this Story."
    And a second 5-star Article is published
    Then the model was told no earlier drafts a person rewrote

  Scenario: The post was wrong, so it is corrected: the old one comes down and the new one goes up
    When the person "ada" corrects the X Delivery with the words "A look at secrets, corrected." through the site's own X channel
    Then the post was deleted at X once
    And generation 1 of the X Delivery is superseded by generation 2
    And generation 2 of the X Delivery has these words in S3 "A look at secrets, corrected."

  Scenario: The same wake delivered twice announces the Story once
    When the announce agent wakes for the Article
    Then the catalog holds 1 Announcement and 1 Delivery
    And exactly one event was handed to the X channel under the Delivery's first attempt id

  Scenario: A person turns off what the drafter learned
    Given the person "ellie" says the last X post should have read "A secret kept from itself." and that it reaches the "channel", because "Lead with the finding, not the title."
    When the person "ada" turns the first example off because "It no longer fits our tone."
    And a second 5-star Article is published
    Then the model was told no earlier drafts a person rewrote
