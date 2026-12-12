Feature: Bring a picture in from a web address
  An agent in a chat host holds an address, not a file. It asks the site to fetch the picture, and the site fetches it in the image function through one safe fetch: https only, public
  hosts only, every redirect checked, the size limit applied, no SVG, the type read from the bytes and not from the server, and no cookies or credentials sent. The picture becomes a
  candidate in private storage, with its credit and its source address, and nothing is written under the site's media. The command line and the hosted tools make the same candidate.
  The fetcher runs against a local test server and a fake resolver; no scenario calls the internet.

  Background:
    Given an editor signed in to the site, with no AWS credentials
    And the site has a Story "story-1"
    And these names resolve
      | name             | addresses                 |
      | images.example   | 93.184.216.34             |
      | cdn.example      | 93.184.216.35             |
      | intranet.example | 10.0.0.5                  |
      | mixed.example    | 93.184.216.36, 10.0.0.6   |
    And the picture server serves a JPEG at "/a.jpg"

  Scenario: An agent on the hosted tools brings in a picture by address
    When an agent runs "images candidates create --story story-1 --image-type cover-photo --url https://images.example/a.jpg --credit 'Photo: A. Person'" on the hosted tools
    Then a candidate with origin "url" exists with that credit and source address
    And its file is under the private candidate prefix and nothing was written under "media/"
    And it records the person, "mcp" and the agent's name
    And the fetch was made by the image function and not by the tools function
    And the server saw no cookie, credential or forwarded header and a plain client name

  Scenario: The command line gives the same candidate
    Given an agent has brought in "https://images.example/a.jpg" on the hosted tools
    When I run the same command with "papyrus"
    Then the candidate is the same one

  Scenario: A picture with its dark twin
    Given the picture server serves a darker JPEG of the same shape at "/a.dark.jpg"
    When an agent runs "images candidates create --story story-1 --image-type cover-photo --url https://images.example/a.jpg --dark-url https://images.example/a.dark.jpg --credit 'Photo: A. Person'" on the hosted tools
    Then the candidate has a dark twin that was fetched from "https://images.example/a.dark.jpg"

  Scenario: The bytes decide the type, not the server
    Given the picture server serves a JPEG labelled "text/html" at "/labelled-html"
    When an agent runs "images candidates create --story story-1 --image-type cover-photo --url https://images.example/labelled-html --credit 'Photo: A. Person'" on the hosted tools
    Then a candidate with origin "url" exists with that credit and source address

  Scenario Outline: An address that must not be fetched
    When I give the address <address>
    Then it is refused with "invalid_argument" and nothing is fetched or stored

    Examples:
      | address                                    |
      | http://images.example/a.jpg                |
      | https://127.0.0.1/a.jpg                    |
      | https://169.254.169.254/latest/meta-data/  |
      | https://[::1]/a.jpg                        |
      | https://intranet.example/a.jpg             |
      | https://mixed.example/a.jpg                |
      | https://100.64.0.1/a.jpg                   |
      | https://224.0.0.1/a.jpg                    |
      | https://0.0.0.0/a.jpg                      |
      | https://[::ffff:127.0.0.1]/a.jpg           |
      | https://[fe80::1]/a.jpg                    |
      | https://[fd00::1]/a.jpg                    |
      | https://user:secret@images.example/a.jpg   |
      | https://images.example:8443/a.jpg          |
      | ftp://images.example/a.jpg                 |

  Scenario: A redirect to a private address
    Given "https://images.example/a.jpg" redirects to "https://10.0.0.5/a.jpg"
    When I give the first address
    Then it is refused and the second address is never requested

  Scenario: A redirect to a name that resolves to a private address
    Given "https://images.example/a.jpg" redirects to "https://intranet.example/a.jpg"
    When I give the first address
    Then it is refused and the second address is never requested

  Scenario: A redirect that goes round in a circle
    Given "https://images.example/a.jpg" redirects to "https://images.example/b.jpg"
    And "https://images.example/b.jpg" redirects to "https://images.example/a.jpg"
    When I give the first address
    Then it is refused naming a loop and the server was asked once for each address

  Scenario: A redirect chain longer than three
    Given "https://images.example/a.jpg" redirects to "https://images.example/b.jpg"
    And "https://images.example/b.jpg" redirects to "https://images.example/c.jpg"
    And "https://images.example/c.jpg" redirects to "https://images.example/d.jpg"
    And "https://images.example/d.jpg" redirects to "https://images.example/e.jpg"
    And the picture server serves a JPEG at "/e.jpg"
    When I give the first address
    Then it is refused naming the limit of 3 redirects and no candidate exists

  Scenario: A redirect to a public address is followed
    Given "https://images.example/a.jpg" redirects to "https://cdn.example/moved.jpg"
    And the picture server serves a JPEG at "/moved.jpg"
    When I give the first address
    Then a candidate with origin "url" exists with that credit and source address
    And the connections went to "93.184.216.34" and then "93.184.216.35"

  Scenario: The name resolves differently the second time
    Given the resolver answers a public address first and a private address afterwards for "flaky.example"
    And the picture server serves a JPEG at "/a.jpg"
    When an agent runs "images candidates create --story story-1 --image-type cover-photo --url https://flaky.example/a.jpg --credit 'Photo: A. Person'" on the hosted tools
    Then the connection goes to the first address only

  Scenario Outline: Too large, the wrong type, or SVG
    Given the picture server answers with <served> at "/served"
    When an agent runs "images candidates create --story story-1 --image-type cover-photo --url https://images.example/served --credit 'Photo: A. Person'" on the hosted tools
    Then it is refused naming <reason>, nothing was stored and no candidate exists

    Examples:
      | served                                       | reason                                    |
      | a body larger than the limit                 | the size limit                            |
      | an HTML page                                 | the type read from the bytes              |
      | an HTML page labelled "image/jpeg"           | the type read from the bytes              |
      | an SVG                                       | SVG                                       |
      | an empty body                                | an empty body                             |
      | a PNG that is cut short                      | a picture that does not decode            |
      | a picture wider than 16383 pixels            | the side limit                            |

  Scenario: A server that does not answer
    Given the picture server does not answer at "/slow"
    When an agent runs "images candidates create --story story-1 --image-type cover-photo --url https://images.example/slow --credit 'Photo: A. Person'" on the hosted tools
    Then it is refused naming a timeout, nothing was stored and no candidate exists

  Scenario: A server that says it has no such picture
    When an agent runs "images candidates create --story story-1 --image-type cover-photo --url https://images.example/missing.jpg --credit 'Photo: A. Person'" on the hosted tools
    Then it is refused naming the status 404, nothing was stored and no candidate exists

  Scenario Outline: A picture host that refuses the server's fetch
    Given the picture server answers <status> at "/blocked.jpg"
    When an agent runs "images candidates create --story story-1 --image-type cover-photo --url https://images.example/blocked.jpg --credit 'Photo: A. Person'" on the hosted tools
    Then it is refused saying the host refused the fetch and naming "images candidates create" with "--file" and "files request", with nothing stored and no candidate

    Examples:
      | status |
      | 429    |
      | 403    |

  Scenario: No credit
    When I give an address with no --credit
    Then it is refused saying a picture from the web needs a credit, and nothing is fetched or stored

  Scenario: A picture from an address is never ours
    When an agent runs "images candidates create --story story-1 --image-type cover-photo --url https://images.example/a.jpg --credit 'Photo: A. Person' --ours" on the hosted tools
    Then it is refused saying the picture cannot be marked ours, and nothing is fetched or stored

  Scenario: Another site's Story
    Given another site has a Story "story-9"
    When an agent runs "images candidates create --story story-9 --image-type cover-photo --url https://images.example/a.jpg --credit 'Photo: A. Person'" on the hosted tools
    Then the hosted tools answer "not_found" and nothing is fetched or stored

  Scenario: The same address fetched twice with the same bytes is one candidate
    When an agent runs "images candidates create --story story-1 --image-type cover-photo --url https://images.example/a.jpg --credit 'Photo: A. Person'" on the hosted tools
    And an agent runs "images candidates create --story story-1 --image-type cover-photo --url https://images.example/a.jpg --credit 'Photo: A. Person'" on the hosted tools
    Then there is one stored picture and one candidate for story-1

  Scenario: Dry run
    When I add --dry-run
    Then nothing is fetched and the answer names the address and the candidate prefix

