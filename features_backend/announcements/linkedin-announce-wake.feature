Feature: The announce agent also drafts a LinkedIn post, under LinkedIn's own mode
  LinkedIn is a channel of the same Announcement as X. Its mode is its own and is off until the owner turns it on, so a site that announces on X announces nothing on LinkedIn
  by itself. The site's rules decide which Stories qualify, the same as on X. A LinkedIn Delivery is drafted under LinkedIn's limit, and its link says it came from LinkedIn.
  Nothing here sends anything: these specs run the announce agent's decision over the real records.

  Background:
    Given a site whose quality floor is 3 stars
    And an X account "mom" is connected to the site
    And the announce agent may act without a person's release
    And the site announces Articles rated 5 stars, in Dry run

  Scenario: LinkedIn is off until the owner turns it on, even when X is announcing
    Given LinkedIn is connected as the company page "5515715" and its mode is off
    When a 5-star Article is published
    Then the Announcement has a Delivery on the channel "x" at all
    And the Announcement has no Delivery on the channel "linkedin"

  Scenario: In a dry run the Announcement gets a LinkedIn Delivery beside the X one
    Given LinkedIn is connected as the company page "5515715" and its mode is dry_run
    When a 5-star Article is published
    Then the Announcement has a Delivery on the channel "x" at all
    And the Announcement has a Delivery for the account "urn:li:organization:5515715" on the channel "linkedin"
    And the LinkedIn Delivery's link carries "utm_source=linkedin"

  Scenario: A LinkedIn that is not connected gets no Delivery
    Given LinkedIn is not connected and its mode is dry_run
    When a 5-star Article is published
    Then the Announcement has no Delivery on the channel "linkedin"
