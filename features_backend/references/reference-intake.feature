@reference-intake
Feature: An editor registers a source as a pending Reference
  An editor adds a reporting source with the publication session they already have, from the Add dialog or as a whole catalog from
  the command line. Intake needs only the address, keeps the first record of a source when it is sent again, and never changes a
  decision a person already made. It works only for the editor's own publication and grants no general write access to the data.

  Scenario: Authorized editor registers and consults a source
    Given an isolated publication intake backend
    When its editor registers a reporting source
    Then the source is pending with attributable provenance
    And its returned record can be linked as consulted without changing the story

  Scenario: Repeat intake preserves the first source record
    Given an isolated publication intake backend
    When its editor repeats intake using a canonical equivalent URL
    Then the same immutable source and provenance are returned

  # The Newsroom's Add dialog sends only the web address. The server fills in the rest, so an editor never has to invent a title,
  # a rationale or a corpus, and the address becomes a real pending Reference that the References page lists at once.
  Scenario: The Add dialog sends only an address
    Given an isolated publication intake backend with one canonical corpus
    When its editor registers an address with nothing else
    Then the address is a pending Reference in the publication's own corpus
    And its title is the address and its rationale says an editor added it from the Newsroom
    And adding the same address again returns the same Reference

  # A large PDF took 65 seconds to read for its preview, past the API's 30 second limit, so the editor saw a Gateway Timeout while the Reference sat
  # pending and unrated. The page is read afterwards, by the enrichment that is queued with the Reference.
  Scenario: The source page is not read while the editor waits
    Given an isolated publication intake backend
    And a source page that would take a minute to read
    When its editor registers a reporting source through the site's intake action
    Then the Reference is recorded at once with no page read in the request
    And no preview is written in the request

  # `papyrus references create` used to create the Reference pending and then make a second, a third and a fourth request to approve, rate and file it. A client
  # that died between them left a pending, unrated Reference. The editor's decision now rides with the address and is part of the record that creates it.
  Scenario: An approval travels with the address and is recorded by the write that creates the Reference
    Given an isolated publication intake backend with the section "Privacy & Security"
    When its editor registers a reporting source approved with 4 stars in the section "security"
    Then the Reference was created accepted, rated 4 stars and filed in the section "Privacy & Security"
    And its vote is recorded as an agent's, so it never trains the Cyclotron
    And the Reference was written once and never updated

  Scenario: An approval with no stars and no section accepts the source
    Given an isolated publication intake backend
    When its editor registers a reporting source approved with nothing else
    Then the Reference was created accepted with no rating and no section
    And its provenance says the Reference began accepted

  Scenario: A section the publication does not have refuses the whole intake before anything is written
    Given an isolated publication intake backend with the section "Privacy & Security"
    When its editor registers a reporting source approved in the section "nowhere"
    Then the registration is refused saying there is no section "nowhere"
    And no intake data is written

  Scenario: Stars outside one to five refuse the whole intake before anything is written
    Given an isolated publication intake backend
    When its editor registers a reporting source approved with 9 stars
    Then the registration is refused saying stars are a whole number from 1 to 5
    And no intake data is written

  Scenario: An approval never changes a source that is already recorded
    Given an isolated publication intake backend with the section "Privacy & Security"
    And its editor already registered the reporting source without an approval
    When its editor registers the same source approved with 4 stars in the section "security"
    Then the source was not created again and is still pending, unrated and unfiled

  Scenario: An address alone is refused when the publication cannot be told from the backend
    Given an isolated publication intake backend
    When its editor registers an address with nothing else
    Then the registration is refused and nothing is written

  Scenario Outline: Intake rejects unauthorized publication access
    Given an isolated publication intake backend
    When intake is requested with <violation>
    Then no intake data is written
    Examples:
      | violation                 |
      | no identity               |
      | a reader role             |
      | another issuer            |
      | another publication       |
      | another corpus            |
      | a caller selected tenant  |

  # A backend that carries a tenant id is refused by default, because knowledge data has no tenant isolation.
  # A site that has its own backend and exactly one publication says so with PAPYRUS_SINGLE_PUBLICATION_BACKEND=true.
  # The flag is read exactly: anything other than the text "true" leaves it off. It never lifts a refusal for a session
  # that carries a tenant, and it never makes a non-editor an editor. Whoever adds a second publication to such a
  # backend must remove the flag first.

  Scenario: An editor of a single-publication backend that carries a tenant can register a source
    Given an isolated publication intake backend
    And the backend carries a tenant and declares that it serves a single publication
    When its editor registers a reporting source
    Then the source is pending with attributable provenance

  Scenario: A backend that carries a tenant and does not declare one publication refuses its editor
    Given an isolated publication intake backend
    And the backend carries a tenant and does not declare that it serves a single publication
    When intake is requested with a valid editor session
    Then no intake data is written
    And the refusal names the setting that declares a single publication

  Scenario Outline: The declaration is read exactly
    Given an isolated publication intake backend
    And the backend carries a tenant and declares "<value>" for the single publication setting
    When intake is requested with a valid editor session
    Then no intake data is written

    Examples:
      | value |
      | True  |
      | 1     |
      | yes   |
      | false |

  Scenario Outline: The declaration never lifts the refusal of a session that carries a tenant
    Given an isolated publication intake backend
    And the backend carries a tenant and declares that it serves a single publication
    When intake is requested with an editor session whose token has the "<claim>" claim
    Then no intake data is written

    Examples:
      | claim            |
      | tenantId         |
      | custom:tenantId  |

  Scenario: The declaration does not make a reader an editor
    Given an isolated publication intake backend
    And the backend carries a tenant and declares that it serves a single publication
    When intake is requested with a reader role
    Then no intake data is written

  Scenario: A catalog from the command line is sent one source at a time and reported as it goes
    A source takes 6 to 12 seconds on the server, so a whole batch in one request can outlast the
    client's read timeout and leave nobody knowing which sources were recorded.
    Given a catalog file of 31 sources and a signed-in editor session
    When the editor runs references create-from-catalog
    Then the command sent 31 requests of one source each, in catalog order
    And it printed one created line per source, numbered "1/31" to "31/31"
    And it ended with a summary of 31 created, 0 already existed and 0 not confirmed

  Scenario: One source that times out is reported and the rest are still sent
    Given a catalog file of 3 sources and a signed-in editor session
    And the second request times out
    When the editor runs references create-from-catalog
    Then the command sent 3 requests of one source each, in catalog order
    And it printed a failed line for "2/3" naming the source
    And it ended with a summary of 2 created, 0 already existed and 1 not confirmed
    And the command failed telling the editor to run the same command again

  Scenario: Running the same catalog again returns the same records and says they already existed
    Given a catalog file of 3 sources and a signed-in editor session
    When the editor runs references create-from-catalog twice
    Then both runs reported the same Reference ids, the second as already existing

  Scenario: A source a person already accepted keeps its status and the output says it already existed
    The run asks for pending, but a Reference that is already recorded is returned as it is. The output must
    not read as if this run had created it as accepted.
    Given a catalog file of 3 sources and a signed-in editor session
    And the catalog source "paper-2" is already recorded and accepted
    When the editor runs references create-from-catalog
    Then it printed an already-existed line for "2/3" showing the status accepted and that pending was not applied
    And the Reference "paper-2" is still accepted on the server
    And it ended with a summary of 2 created, 1 already existed and 0 not confirmed

  Scenario: A backend that does not say whether a Reference was created is reported as unknown
    The CLI needs a backend at the same or later version. Without the field it does not guess.
    Given a catalog file of 1 sources and a signed-in editor session
    And the backend does not report whether a request created a Reference
    When the editor runs references create-from-catalog
    Then it printed that the outcome of "1/1" is unknown because the backend predates this CLI
    And the summary counts 1 outcome as unknown

