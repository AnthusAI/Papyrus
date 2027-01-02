Feature: The Announcements page sets up LinkedIn from any device
  The site owner can connect LinkedIn from the Announcements page alone, on a phone or a tablet, with no terminal. The page shows
  the redirect address to register at LinkedIn, takes the app's keys (the secret is write-only), takes the Company Page's ID number
  and connects. The demo workspace uses fixture data and never contacts LinkedIn.

  @brand-agnostic
  Scenario: The page shows the redirect address to copy, at the address the callback page is served from
    Given I open the announcements page at 390 by 844
    Then the LinkedIn redirect address should end with "/settings/announcements/linkedin/callback" and have a Copy button

  @brand-agnostic
  Scenario: The keys are saved, the secret is never shown again, and the page ID is required for a Company Page
    Given I open the announcements page at 390 by 844
    When I enter the LinkedIn client ID "li-client-123" and the client secret "li-s3cret-value" and save the keys
    Then the LinkedIn secret should be reported saved and the text "li-s3cret-value" should not appear anywhere on the page
    And Connect LinkedIn should be unavailable until a Company Page ID number is saved
    When I save the LinkedIn Company Page ID "98765432"
    Then Connect LinkedIn should be available

  @brand-agnostic
  Scenario: Connecting and disconnecting LinkedIn
    Given I open the announcements page at 390 by 844
    When I enter the LinkedIn client ID "li-client-123" and the client secret "li-s3cret-value" and save the keys
    And I save the LinkedIn Company Page ID "98765432"
    And I choose Connect LinkedIn
    Then the LinkedIn connection should read "Connected: posting as Company Page 98765432"
    When I choose Disconnect LinkedIn
    Then the LinkedIn connection should read "Not connected"
