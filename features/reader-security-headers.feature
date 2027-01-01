Feature: Reader pages carry a response headers policy
  Every page and machine file a site's public distribution answers carries the same response headers: strict transport security without
  subdomains or preload, no content sniffing, a referrer policy, a permissions policy, and frame ancestors that name the site and the
  origins its settings list (the newsroom draws reader pages in a frame for previews, so there is no X-Frame-Options). The content policy
  only reports at first; a site's settings can switch it to enforce.
  These scenarios read the distribution the site backend synthesizes (amplify/publication/s3-projection.ts):
  scripts/test-reader-security-headers.ts (npm run test:reader-security-headers).

  Scenario: Pages and machine files carry the headers
    Given a site whose publication creates its own distribution and lists its newsroom origin
    Then the default behavior and every machine file behavior carry the security headers
    And no behavior sends X-Frame-Options

  Scenario: Frame ancestors name the site and the newsroom
    Given a site whose publication creates its own distribution and lists its newsroom origin
    Then frame-ancestors names the site and the newsroom origin

  Scenario: The content policy only reports
    Given a site whose publication creates its own distribution and lists its newsroom origin
    Then the content policy is sent as report-only and blocks nothing

  Scenario: A site can enforce its content policy
    Given a site whose publication sets the content policy to enforce
    Then the content policy is enforced and there is no report-only header

  Scenario: Machine files stay readable from any origin
    Given a site whose publication creates its own distribution and lists its newsroom origin
    Then the machine file behaviors keep the cross-origin policy
