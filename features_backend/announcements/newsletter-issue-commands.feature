Feature: An editor or an agent lists roundup issues and mails a test copy to the signed-in account on any site
  The console lists a site's roundup issues, opens one and mails a test copy to the editor's own address. Everything a person does there is also a command on the command line and a tool
  for an agent signed in as that person: papyrus announcements issues list, issues show and deliveries test-send DELIVERY. The issues are read from the announcement records (an email Delivery
  of an Announcement with the once-only key roundup:<list>:<date>), so they are the same on a site that sends through the notifications plugin as on one that sends through the newsletter
  plugin. The test copy is mailed by the site's own mailer to the verified address of the account signed in; the command takes no address, approves nothing and reaches no reader.

  Background:
    Given a site that sends through the notifications plugin has the weekly issue "delivery-9" as a draft and the daily issue "delivery-8" as approved
    And the console of the site is at "https://console.example.test/newsroom"

  Scenario: The issues list gives each issue's id, list, status and console link
    When the signed-in account lists the newsletter issues
    Then the list has the issue "delivery-9" of the list "weekly" with the status "draft"
    And its console link is "https://console.example.test/newsroom/announcements/delivery-9"

  Scenario: The list is read from the records, whatever plugin sends the mail
    When the signed-in account lists the newsletter issues
    Then the site was asked for no newsletter operation
    And the list holds only roundup issues

  Scenario: One issue can be read by its id
    When the signed-in account shows the newsletter issue "delivery-9"
    Then the issue shown is "delivery-9" with the entries "Tides" and "Moons" and the same console link

  Scenario: The test copy names the issue and its words and no address
    When the signed-in account mails a test copy of the issue "delivery-9"
    Then the site was asked to mail a test of the issue "delivery-9" and was given no address
    And the answer says the test reached no reader and approved and scheduled nothing

  Scenario: A dry run checks the copy and sends nothing
    When the signed-in account mails a dry-run test copy of the issue "delivery-9"
    Then the site was asked to check the test of the issue "delivery-9" only
    And the answer says the test copy was only checked

  Scenario: The exact email of an issue can be read without sending anything
    When the signed-in account shows the email of the issue "delivery-9"
    Then the site was asked for the email of the issue "delivery-9" and nothing was mailed
    And the answer carries the email's subject, HTML and text and says nobody was reached

  Scenario: A site too old to show the email only checks the issue, and the command says so
    Given the site is an older version that ignores the request to show the email
    When the signed-in account shows the email of the issue "delivery-9"
    Then the site was asked for the email of the issue "delivery-9" and nothing was mailed
    And the newsletter command is refused saying "update the site"

  Scenario: A missing postal address stops the test copy, in the site's words
    Given the site has no postal address set
    When the signed-in account mails a test copy of the issue "delivery-9"
    Then the newsletter command is refused saying "Configure the site's postal address"

  Scenario: An account with no verified email address stops the test copy
    Given the signed-in account has no verified email address
    When the signed-in account mails a test copy of the issue "delivery-9"
    Then the newsletter command is refused saying "no verified email address"

  Scenario: An issue with no entries is not mailed
    Given the issue "delivery-9" has no entries
    When the signed-in account mails a test copy of the issue "delivery-9"
    Then the newsletter command is refused saying "no entries"
    And the site was asked nothing

  Scenario: An issue that does not exist is refused
    When the signed-in account mails a test copy of the issue "delivery-404"
    Then the newsletter command is refused saying "not an issue of a roundup list"

  Scenario: A site with only the newsletter plugin is still served
    Given the site has only the newsletter plugin
    When the signed-in account mails a test copy of the issue "delivery-9"
    Then the site was asked for the newsletter plugin's test send of the issue "delivery-9"

  Scenario: The three commands are on the command line and on the hosted tools
    Then the commands "announcements issues list", "announcements issues show" and "announcements deliveries test-send" are registered, and the test send takes the delivery, an optional address and a dry run
