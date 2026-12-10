Feature: Any standard MCP client connects through a client ID metadata document
  A client identifies itself with an HTTPS URL it hosts (a client ID metadata document, CIMD). The site fetches the document when a person
  starts a connection, checks it, and shows the person who is asking. There is no list of clients to configure and no registration step.
  Executable by scripts/test-mcp-oauth-clients.ts (the HTTP routes, a local test server for the documents) and
  scripts/test-mcp-oauth-metadata-fetch.ts (the fetcher's refusals).

  Scenario: A client with a metadata URL connects end to end
    Given a client whose client_id is the URL of a valid metadata document
    When the client starts authorization, the person approves, and the client exchanges the code
    Then the client receives a code at a redirect its document lists and then its tokens

  Scenario: A document or fetch that cannot be trusted is refused with the safe page
    Given metadata documents that name another client_id, redirect, grow past 5 KB, answer other than 200, hold a secret, lack a client_name or sit on a private address
    When a client starts authorization with each of them
    Then each is refused with the safe page, nothing is stored, and the browser is never sent to the client

  Scenario: A callback must match the document exactly except for a loopback port
    Given a document that lists an HTTPS callback and a loopback callback
    When the client asks for another path, another HTTPS port, or a different loopback port
    Then only the loopback port may differ, and the consent page warns that a loopback app runs on this computer

  Scenario: Only valid documents are cached
    Given a document served with a Cache-Control lifetime and one that fails and then recovers
    When authorization starts several times
    Then the valid document is fetched once, and a failure is fetched again next time

  Scenario: The fetcher never reaches a special-use address
    Given host names that resolve to loopback, private, link-local, carrier-grade NAT, multicast and IPv4-mapped addresses
    When the fetcher resolves them
    Then it refuses before connecting, and it connects to the address it checked and follows no redirect

  Scenario: The consent page says who is asking
    Given a client with a valid document
    When the person opens the consent page
    Then it shows the name the client claims, the host the document came from, and the callback address

  Scenario: The token endpoint binds the grant to its client
    Given a code issued to one client
    When another client_id, or a name that is not a metadata URL, presents it
    Then the token endpoint answers invalid_client

  Scenario: Discovery advertises client ID metadata documents
    Given the authorization server metadata
    When a client reads it
    Then it says client_id_metadata_document_supported is true and names no registration endpoint
