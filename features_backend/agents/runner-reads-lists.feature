Feature: The procedure runner reads a site's lists document and can never change it
  The announce agent and the roundup assembler read each list's cadence and rule from the site's lists document, which sits in the site's media bucket under
  tenants/<tenant>/site/lists/. The runner's role is the one all sites share, so its grant is written in the runner's stack, by site-wide prefix, like the grants for
  the agents' policy documents and the cyclotron store. Without it the announce agent failed with AccessDenied on Machines on Machines (PPY-0bb72a).

  Scenario: The runner's role may read the lists document of any site
    Given the procedure runner's stack template
    When I read the statement named "SiteListsDocument"
    Then the statement allows only "s3:GetObject"
    And the statement's resource ends with "/tenants/*/site/lists/*"

  Scenario: The runner may not write the lists document or read the rest of a site's bucket
    Given the procedure runner's stack template
    When I read every statement of the runner's role that touches a site's bucket
    Then no statement that allows "s3:PutObject" names "/tenants/*/site/lists/*"
    And no statement names the whole of a site's bucket
