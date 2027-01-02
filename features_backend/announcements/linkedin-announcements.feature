Feature: A publication announces its Stories on its LinkedIn page
  LinkedIn is a channel of an Announcement like X. The page's owner brings a LinkedIn developer app approved for the Community Management API; Papyrus keeps the
  keys in encrypted storage and never shows them again, and tells the owner to sign in again before LinkedIn's sixty days of access run out. A LinkedIn post is
  measured in characters against a shorter house limit than LinkedIn's own, and its links are tagged as coming from LinkedIn. These scenarios run against a fake
  LinkedIn, so nothing here posts anywhere.

  Background:
    Given a site "mom" with a fake LinkedIn and encrypted parameter storage

  Scenario: Entering the app's keys shows the client id and never the secret
    When the owner saves the LinkedIn app's client id "client-1" and client secret "secret-1"
    Then the connection shows the client id "client-1" and says the secret is saved
    And no answer shown to the owner contains "secret-1"
    And the secret is stored at "/papyrus/mom/announcements/linkedin/client-secret"

  Scenario: Connecting a company page asks LinkedIn for permission to post as the page
    Given the owner saved the LinkedIn app's keys
    And the owner chose the company page "5515715" as the author
    When the owner connects LinkedIn and approves
    Then the permission asked for was "w_organization_social"
    And the connection shows the author "urn:li:organization:5515715" as connected
    And the access token is stored at "/papyrus/mom/announcements/linkedin/5515715/access-token"

  Scenario: A LinkedIn app that was not granted the page permission does not connect
    Given the owner saved the LinkedIn app's keys
    And the owner chose the company page "5515715" as the author
    When the owner connects LinkedIn and LinkedIn grants only "r_liteprofile"
    Then the connection is refused saying LinkedIn did not grant "w_organization_social"

  Scenario: The owner is warned before access runs out when LinkedIn gave no refresh token
    Given a connected company page whose LinkedIn gave no refresh token
    When 55 days pass
    Then the connection says 5 days of access are left
    And the connection warns the owner to sign in to LinkedIn again

  Scenario: Access that ran out with no refresh token needs signing in again and pauses announcements
    Given a connected company page whose LinkedIn gave no refresh token
    When 61 days pass
    And a post asks for the access token
    Then the request is refused saying the connection needs to be made again
    And announcements are paused as disconnected

  Scenario: Access that ran out is refreshed when LinkedIn gave a refresh token
    Given a connected company page whose LinkedIn gave a refresh token
    When 61 days pass
    And a post asks for the access token
    Then the post gets a new access token

  Scenario: A LinkedIn draft is told its own limit and tags its link as LinkedIn
    When a draft for LinkedIn is prepared
    Then the model is told the post must be at most 1158 characters
    And the draft's link carries "utm_source=linkedin"

  Scenario: A draft that fits LinkedIn but is too long for X passes only on LinkedIn
    When a draft of 540 characters is checked for LinkedIn and for X
    Then its length check passes on LinkedIn
    And its length check fails on X

  Scenario: Only an admin changes the LinkedIn connection, and an editor can read it
    When an editor asks the function to save the LinkedIn app keys
    Then the function refuses with "Your role cannot do this."
    And an editor can read the LinkedIn connection through the function

  Scenario: An admin's answers through the function never carry the secret
    When an admin asks the function to save the LinkedIn app keys "client-1" and "secret-1"
    Then the function's answer holds no "secret-1"
