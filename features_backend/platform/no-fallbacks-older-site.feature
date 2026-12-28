Feature: A site older than the client is refused, not served with fewer fields
  One client serves every site, and it used to cope with a site on an older release by asking the site which fields it had, by
  sending a refused read again without the newer fields, and by sending a refused write again without them. A missing field then
  looked like an empty value, and a write quietly dropped part of what it was given. Every site now runs the release that carries a
  field before any client uses it, so the client sends each request once, as written. A site that does not know a field or an
  operation is behind the client: the request stops and says so, with the site's own words and the fact that nothing ran.

  Scenario: A read that names a field the site does not know stops and names the site as older
    Given a site whose data API does not know the field "starRating"
    When the client reads Stories with that field
    Then the request stops and says the site is on an older release than the client
    And the refusal carries the site's own words about "starRating"
    And the site was asked once

  Scenario: A write that names a field the site does not know stops and is not sent again without it
    Given a site whose data API does not know the field "mediumFeedKey"
    When the client writes a Reference with that field
    Then the request stops and says the site is on an older release than the client
    And the refusal says nothing was read or written
    And the site was asked once

  Scenario: Any other failure is reported as it is
    Given a site whose data API answers "Not Authorized to access listItems on type Query"
    When the client reads Stories
    Then the request stops with the site's own error and does not call the site older

  Scenario: The client keeps no list of fields a site may lack
    Then the authoring client keeps no newer-field list, no field probe before a write and no tolerant list helper
