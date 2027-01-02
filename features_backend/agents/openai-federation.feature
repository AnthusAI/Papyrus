Feature: A procedure can sign in to OpenAI with the runner's own identity instead of a stored key
  A stored OpenAI key expires or is cancelled, and every site that shares it stops. OpenAI can instead trust the procedure runner's AWS role: AWS vouches for
  the role in a token that lives five minutes, and OpenAI exchanges it for an access token that lives at most an hour. One parameter, `/papyrus/openai/federation`,
  holds the two OpenAI identifiers and the keys of the procedures that sign in this way, so one procedure can move at a time. Every other procedure uses its site's
  stored key as before. The two ways never stand in for each other, and every run's log line says which one it used.

  Scenario: With no federation parameter every procedure uses the stored key
    Given no federation parameter exists
    When the runner gets the OpenAI credential for "machines.story-localize"
    Then the run uses the site's stored key
    And OpenAI was asked for no token
    And the log says the run signed in by "stored_key"

  Scenario: A named procedure signs in by federation and its stored key is never read
    Given the federation parameter names "machines.story-localize"
    When the runner gets the OpenAI credential for "machines.story-localize"
    Then the run uses the access token OpenAI issued
    And the stored key was not read
    And the log says the run signed in by "federation" and how long the token lives
    And no token is in the log

  Scenario: OpenAI is told which role asks and which identity it maps to
    Given the federation parameter names "machines.story-localize"
    When the runner gets the OpenAI credential for "machines.story-localize"
    Then the exchange carries the role's AWS token, the identity provider and the service account the parameter names

  Scenario: A procedure the parameter does not name keeps its stored key
    Given the federation parameter names "machines.story-localize"
    When the runner gets the OpenAI credential for "shipped.story-localize"
    Then the run uses the site's stored key
    And OpenAI was asked for no token

  Scenario: A refused exchange stops the run and the stored key is not tried
    Given the federation parameter names "machines.story-localize"
    And OpenAI refuses the exchange with 401 "invalid_grant"
    When the runner gets the OpenAI credential for "machines.story-localize"
    Then the sign-in fails and says "401 (invalid_grant)"
    And the stored key was not read

  Scenario: An AWS refusal stops the run and the stored key is not tried
    Given the federation parameter names "machines.story-localize"
    And AWS refuses to issue the role's token
    When the runner gets the OpenAI credential for "machines.story-localize"
    Then the sign-in fails and says "AWS did not issue an identity token"
    And the stored key was not read

  Scenario: A malformed parameter moves no procedure and is reported
    Given the federation parameter is malformed
    When the runner gets the OpenAI credential for "machines.story-localize"
    Then the run uses the site's stored key
    And the log warns that the federation parameter is unreadable

  Scenario: The runner's role may ask AWS for a token for OpenAI only, and only a short one
    Given the runner role that the release deploys
    Then its role may read the federation parameter and may not write it
    And its role may ask for an identity token only for OpenAI and for at most 300 seconds
