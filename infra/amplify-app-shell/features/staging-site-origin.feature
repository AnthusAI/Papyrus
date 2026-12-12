Feature: A site served by its own edge names its staging host
  A site whose public host is served by its own CloudFront edge sets cms.siteOrigin and has no Amplify domain association. Its
  staging branch then has no host of its own: PAPYRUS_SITE_ORIGIN and NEXT_PUBLIC_PAPYRUS_STAGING_URL on staging are the Amplify
  default domain (https://staging.<app>.amplifyapp.com). cms.stagingSiteOrigin is the staging counterpart of cms.siteOrigin: the
  https origin of the staging host that the site's edge serves (for p.apyr.us, https://staging.p.apyr.us). The edge, its certificate
  and its DNS records are the site's edge stack; the app shell only names the origin. Executable by scripts/test-staging-site-origin.ts.

  Scenario: The staging branch uses the staging host on the edge
    Given a site with cms.siteOrigin "https://shipped.anth.us", staging on, and cms.stagingSiteOrigin "https://staging.shipped.anth.us"
    When the app shell template is synthesized
    Then the staging branch's PAPYRUS_SITE_ORIGIN and NEXT_PUBLIC_PAPYRUS_STAGING_URL are "https://staging.shipped.anth.us"
    And the OAuth redirect list of both branches has "https://staging.shipped.anth.us/" beside the staging Amplify default domain
    And the StagingOrigin output is "https://staging.shipped.anth.us/"
    And the production branch's PAPYRUS_SITE_ORIGIN stays "https://shipped.anth.us"
    And the template has no Amplify domain association

  Scenario: Without the setting nothing changes
    Given the same site without cms.stagingSiteOrigin
    When the app shell template is synthesized
    Then the staging branch's PAPYRUS_SITE_ORIGIN and NEXT_PUBLIC_PAPYRUS_STAGING_URL are the staging Amplify default domain
    And the StagingOrigin output is the staging Amplify default domain

  Scenario: The setting is an https origin for a separate staging host on an edge site
    Given cms.stagingSiteOrigin that is not an https origin, or with no cms.siteOrigin, or with cms.staging false, or equal to cms.siteOrigin or cms.consoleOrigin
    When the site config is validated
    Then validation fails naming cms.stagingSiteOrigin
