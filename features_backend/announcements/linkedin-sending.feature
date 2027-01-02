Feature: LinkedIn posts go out only when the owner turned LinkedIn on, and never as a backlog
  Sending is the one step that reaches a real account, so it has its own guards. LinkedIn's mode is its own: a site whose X is on sends nothing to LinkedIn until the owner turns LinkedIn on.
  Turning it on covers Stories published from then on, never the Stories the site published before. Every post is the one the owner can read as a Delivery first, handed over once.
  These specs run against a fake LinkedIn sender: nothing here reaches LinkedIn.

  Background:
    Given a site whose quality floor is 3 stars
    And an X account "mom" is connected to the site
    And the announce agent may act without a person's release
    And the site announces Articles rated 5 stars, in Dry run

  Scenario: With LinkedIn on, a post goes out once as the company page
    Given LinkedIn is connected as the company page "5515715" and its mode is on
    And a 5-star Article is published
    When the deliver side sends what is due on LinkedIn
    Then LinkedIn was handed exactly one post as the company page with the Story's title
    And the LinkedIn Delivery is sent and points at its post

  Scenario: A dry run drafts the post and sends nothing
    Given LinkedIn is connected as the company page "5515715" and its mode is dry_run
    And a 5-star Article is published
    When the deliver side sends what is due on LinkedIn
    Then LinkedIn was handed nothing

  Scenario: A paused LinkedIn sends nothing
    Given LinkedIn is connected as the company page "5515715" and its mode is on
    And a 5-star Article is published
    And LinkedIn is paused
    When the deliver side sends what is due on LinkedIn
    Then LinkedIn was handed nothing

  Scenario: LinkedIn on at a site with no LinkedIn sender says so and sends nothing
    Given LinkedIn is connected as the company page "5515715" and its mode is on
    And a 5-star Article is published
    When the deliver side sends what is due on LinkedIn at a site with no LinkedIn sender
    Then the send is refused saying "no LinkedIn sender installed"

  Scenario: Turning LinkedIn on announces nothing that was published before
    Given LinkedIn is connected as the company page "5515715" and its mode is on
    And LinkedIn's mode began at "2099-01-01T00:00:00Z"
    When a 5-star Article is published
    Then the Announcement has a Delivery on the channel "x" at all
    And the Announcement has no Delivery on the channel "linkedin"
