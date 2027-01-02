Feature: Public machine files are readable from any website, and nothing else changes
  A Papyrus site publishes feeds, llms.txt and a Markdown twin of every page for people's tools and agents to read. A page
  on another site (p.apyr.us showing Machines on Machines' feed.xml) fetches those files in the visitor's browser, and the
  browser refuses unless the response says any origin may read it. The site's public CloudFront distribution therefore
  answers /feed.xml, /atom.xml, /llms.txt, /llms-full.txt and every *.md with Access-Control-Allow-Origin: *, for GET and
  HEAD only and without credentials, through a CloudFront response headers policy that never overrides a header the origin
  sent. HTML pages, /api, /newsroom, the CMS paths and every authenticated path keep the headers they have today.
  These scenarios read the distribution the site backend synthesizes (amplify/publication/s3-projection.ts) and the
  hand-run edge templates under infra/edge: scripts/test-public-machine-files-cors.ts (npm run test:public-machine-files-cors).

  Scenario: A site whose backend creates its distribution lists every public machine file
    Given a site whose publication creates its own distribution
    Then the distribution has a cache behavior for "/feed.xml", "/atom.xml", "/llms.txt", "/llms-full.txt" and "*.md"
    And each of those behaviors attaches the cross-origin policy

  Scenario: The policy lets any origin read, with GET and HEAD, and no credentials
    Given a site whose publication creates its own distribution
    Then the cross-origin policy allows the origin "*"
    And the cross-origin policy allows only the methods "GET" and "HEAD"
    And the cross-origin policy does not allow credentials
    And the cross-origin policy does not override a header the origin sent
    And the cross-origin policy lets a browser cache the preflight answer for one day

  Scenario: HTML pages keep their headers
    Given a site whose publication creates its own distribution
    Then the default behavior has no cross-origin policy

  Scenario Outline: A machine file still goes through the same edge functions as every other page
    Given the edge template "<template>"
    Then every public machine file behavior has the default behavior's viewer functions and origin
    And every public machine file behavior allows only GET and HEAD

    Examples:
      | template                |
      | s3-projection-cms.yaml  |
      | pilobol-us.yaml         |
      | threat-intelligence.yaml |

  Scenario Outline: The CMS and authenticated paths keep their headers
    Given the edge template "<template>"
    Then no behavior for the CMS origin has the cross-origin policy
    And the public machine file behaviors come after the CMS behaviors, so /api, /newsroom and /_next win

    Examples:
      | template                |
      | s3-projection-cms.yaml  |
      | threat-intelligence.yaml |
