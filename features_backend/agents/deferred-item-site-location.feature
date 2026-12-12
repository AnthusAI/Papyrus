Feature: A deferred monitor item is retried where the site is now, not where it was when it was deferred
  An item the router defers at an automation's limit keeps the request it was deferred with, and a later start sends it. Where the site is
  (its backend address, its model key, its tenant and the bucket that holds its agent policy) belongs to the router's publication, and the
  publication can change while an item waits. On 2026-12-10 eight TTAB rulings were deferred for Distinctive Mark before its router config
  named its tenant and bucket. The config was right by the next day, but each retry sent the request stored on its row, with no policy
  location, and the runner refused it as no_site_policy: a ruling was lost to every sweep.

  So a retry takes those four fields from the router's publication as it is when the item starts, whichever starts it: the router's
  sweep, or the runner when a slot frees. Nothing else in the stored request changes. A publication the router no longer delivers to
  starts nothing: the row keeps waiting.

  Background:
    Given the TTAB monitor delivers three new decisions to Distinctive Mark, whose automation has room for 1 at a time
    And the router has started one ruling analysis and deferred the other two
    And the deferred rows were stored before the router config named the site's tenant and bucket
    And the started run's trigger row now says failed

  Scenario: The router's sweep retries a deferred item with the tenant and bucket the config names now
    When the router sweeps again after the slot freed
    Then one deferred ruling is started and it names the tenant and bucket of the router config

  Scenario: The runner starts the next deferred item with the tenant and bucket the config names now
    When the runner starts the next deferred item for that trigger
    Then one wake is sent, for the oldest deferred ruling, with its own wake key and the automation's timeout
    And the wake names the tenant and bucket of the router config

  Scenario: A bucket the config changed while the item waited is the one used
    Given the router config now names another bucket for the site
    When the runner starts the next deferred item for that trigger
    Then the wake names the tenant and bucket of the router config

  Scenario: An item for a publication the router no longer delivers to keeps waiting
    Given the router config no longer lists the publication
    When the runner starts the next deferred item for that trigger
    Then no wake is sent
    And the oldest deferred ruling still says deferred
