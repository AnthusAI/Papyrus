@backend @reference-previews
Feature: A Reference an editor adds gets its link preview from its own asynchronous task, on every site
  Reading a large PDF for its preview took 65 seconds, past the API's 30 second limit, so the request that added a Reference no longer reads the page. The preview used to
  be left to the Reference's queued enrichment, which exists only where the site's Cyclotron decides: a site without cloud predictions had no queue at all, and on a site
  whose monitors are switched off nothing reads the queue. So the creation of the Reference itself asks for the preview, once per new Reference, as an asynchronous
  invocation of the same function (the way a page build is run later). It needs no prediction, no router and no schedule. Lambda retries a task that failed and sends
  it to the dead letter queue when the retries end, and the Reference stands without a preview meanwhile. An address that is already a Reference is not asked for again.

  Scenario: A new Reference is asked for its preview as its own task whether or not the site has cloud predictions
    Given an isolated publication intake backend
    And the site has no cloud predictions configured
    When its editor adds a reporting source through the site's intake action
    Then one reference-preview task was scheduled, for the new Reference
    And the answer says one preview was requested and scheduled
    And no page was read in the request

  Scenario: An address that is already a Reference is not asked for again
    Given an isolated publication intake backend
    And its editor added a reporting source through the site's intake action
    When its editor adds the same source through the site's intake action again
    Then no reference-preview task was scheduled for the second request

  Scenario: The task attaches the preview the page declares
    Given a Reference with no preview whose page declares the picture "https://cdn.example.org/alpha.jpg"
    When the reference-preview task runs with 60 seconds left
    Then the task wrote the preview with the image "https://cdn.example.org/alpha.jpg"
    And the page was read for no longer than the time the task had left

  Scenario: A task that finds the preview already there reads nothing
    Given a Reference that already has a preview
    When the reference-preview task runs with 60 seconds left
    Then the task reports the preview exists and no page was read

  Scenario: A page that cannot be read fails the task so that it is retried
    Given a Reference with no preview whose page cannot be read
    When the reference-preview task runs with 60 seconds left
    Then the task failed and Lambda would retry it
    And no preview was written for the Reference

  Scenario: A Reference that is gone is skipped without a retry
    Given a Reference that has been superseded by a newer version
    When the reference-preview task runs with 60 seconds left
    Then the task reports it skipped and no page was read

  Scenario: A task that cannot be scheduled is reported in the answer
    Given an isolated publication intake backend
    And the invocation of the task fails
    When its editor adds a reporting source through the site's intake action
    Then the answer says one preview was requested and none was scheduled
