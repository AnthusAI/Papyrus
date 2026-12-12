Feature: A site's wakes can run on AgentCore, and the queue is answered the same way
  The procedure runner Lambda is the consumer of every site's wake queue. The release writes one switch, the parameter `/papyrus/agent-runtime/switch`,
  naming the runtime and the sites that run there (the runner's own `PAPYRUS_AGENTCORE_RUNTIME_ARN` and `PAPYRUS_AGENTCORE_SITES`, when set, are used
  instead). A switched site has its wakes run in the AgentCore runtime: the Lambda holds the message, sends the queue's event to the runtime in one request, and answers the queue with the
  runtime's answer. The runtime runs the same code the Lambda runs, so the run record, the policy, the spend brake and settling are unchanged. A site
  that is not named, and every site when no runtime is configured, runs in the Lambda as before. One wake is one AgentCore session, named by a digest
  of the wake key, so the delivery that settles a wake reaches the session that ran it.

  Scenario: A site that is not switched over runs in the Lambda
    Given the runner is configured with an AgentCore runtime for the site "machines"
    When a wake for the site "distinctive" arrives
    Then the wake runs in the Lambda and the runtime is not called

  Scenario: Nothing is sent anywhere when no runtime is configured
    Given the runner names the site "machines" but has no AgentCore runtime
    When a wake for the site "machines" arrives
    Then the wake runs in the Lambda and the runtime is not called

  Scenario: A switched site's wake runs in the runtime and the queue gets its result
    Given the runner is configured with an AgentCore runtime for the site "machines"
    When a wake for the site "machines" arrives
    Then the runtime is called once, in the session named by the digest of the wake key
    And the runtime ran the wake with the queue's own event
    And the Lambda answers the queue with the run's result

  Scenario: The runtime stops before the Lambda does
    Given the runner is configured with an AgentCore runtime for the site "machines"
    When a wake for the site "machines" arrives with 900 seconds left
    Then the run in the runtime is told it has 880 seconds

  Scenario: A run that raises in the runtime leaves the message on the queue
    Given the runner is configured with an AgentCore runtime for the site "machines"
    And the run in the runtime will raise
    When a wake for the site "machines" arrives
    Then the Lambda raises, so the message stays on the queue

  Scenario: A runtime that cannot be reached leaves the message on the queue
    Given the runner is configured with an AgentCore runtime for the site "machines"
    And the runtime cannot be reached
    When a wake for the site "machines" arrives
    Then the Lambda raises, so the message stays on the queue

  Scenario: A message that is not a wake is refused by the Lambda itself
    Given the runner is configured with an AgentCore runtime for the site "machines"
    When a message that is not a wake arrives
    Then the wake runs in the Lambda and the runtime is not called

  Scenario: The release's switch moves a site
    Given the release has written the switch for the site "machines"
    When a wake for the site "machines" arrives
    Then the runtime is called once, in the session named by the digest of the wake key

  Scenario: The release's switch leaves the other sites in the Lambda
    Given the release has written the switch for the site "machines"
    When a wake for the site "distinctive" arrives
    Then the wake runs in the Lambda and the runtime is not called

  Scenario: With no switch written, every site runs in the Lambda
    Given the release has written no switch
    When a wake for the site "machines" arrives
    Then the wake runs in the Lambda and the runtime is not called

  Scenario: A switch that cannot be read switches nothing
    Given the switch cannot be read
    When a wake for the site "machines" arrives
    Then the wake runs in the Lambda and the runtime is not called
