Feature: An editor or an agent lists newsletter issues and mails a test copy to the signed-in account
  The console's Newsletter panel lists a site's issues, opens one and mails a test copy to the editor's own address. Everything a person does there is also a command on the command line and
  a tool for an agent signed in as that person: papyrus announcements issues list, issues show and deliveries test-send DELIVERY. They ask the site's own newsletter service with the
  caller's token, so the checks are the service's. The test copy goes to the address of the account signed in; the command takes no address, approves nothing and reaches no reader.

  Background:
    Given the site's newsletter service has the weekly issue "delivery-9" as a draft
    And the console of the site is at "https://console.example.test/newsroom"

  Scenario: The issues list gives each issue's id, list, status and console link
    When the signed-in account lists the newsletter issues
    Then the list has the issue "delivery-9" of the list "weekly" with the status "draft"
    And its console link is "https://console.example.test/newsroom/announcements/delivery%239"

  Scenario: One issue can be read by its id
    When the signed-in account shows the newsletter issue "delivery-9"
    Then the issue shown is "delivery-9" with the subject "The weekly: tides" and the same console link

  Scenario: The test copy names the issue and no address
    When the signed-in account mails a test copy of the issue "delivery-9"
    Then the newsletter service was asked to mail a test of the issue "delivery-9" and was given no address
    And the answer says the test reached no reader and approved and scheduled nothing

  Scenario: A missing postal address stops the test copy, in the service's words
    Given the site has no postal address set
    When the signed-in account mails a test copy of the issue "delivery-9"
    Then the newsletter command is refused saying "Configure the postal address before sending."

  Scenario: An issue that does not exist is refused
    When the signed-in account mails a test copy of the issue "delivery-404"
    Then the newsletter command is refused saying "No such issue."

  Scenario: The three commands are on the command line and on the hosted tools
    Then the commands "announcements issues list", "announcements issues show" and "announcements deliveries test-send" are registered, and the test send takes only the delivery
