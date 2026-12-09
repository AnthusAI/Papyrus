Feature: A sending domain made by an app shell publishes its DKIM records from Git
  A site's app shell creates the SES identity of its sending domain with Easy DKIM and outputs the three DKIM tokens, but it
  creates no DNS records. Until the CNAME records exist, receiving mail systems cannot check the domain's signatures and SES
  does not verify the domain. The records are published by a template in Git that the release applies, one stack per
  sending domain; nobody makes a DNS record by hand. The release reads the record names and values from the app shell's outputs,
  so the tokens never sit in Git and a replaced identity's new tokens follow on the next release.

  Scenario: Each of the three records is a CNAME from the app shell's record name to its value
    Given the DKIM template
    Then it makes exactly three CNAME records, each named by a record-name parameter and pointing at its record-value parameter

  Scenario: The template accepts only well-formed DKIM names and values
    Given the DKIM template
    Then every record name must look like "<token>._domainkey.<domain>" and every value like "<token>.dkim.amazonses.com"

  Scenario: Both app-shell sending domains get their records through the release
    Given the release stack list
    Then there is a DKIM stack for the domain "mail.anth.us" and one for the domain "mail.threat-intelligence.anth.us"
    And both use the DKIM template and look up the zone "anth.us"
    And each reads all six record names and values from its site's app shell outputs, never from a literal

  Scenario: The release's roles may drive the DKIM stacks
    Given the release roles template
    Then the plan role may read the DKIM stacks
    And the deploy role may drive the DKIM stacks only through the service role
