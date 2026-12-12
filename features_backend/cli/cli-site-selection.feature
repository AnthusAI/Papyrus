Feature: An editor picks a signed-in site and runs any newsroom command from any directory
  A person who has signed in with `papyrus login` should not need a file from the Amplify
  build, an endpoint variable, a tenant variable or an AWS login to work on a site. The CLI
  chooses the site in a fixed order: the site the person names, then the endpoint variable,
  then the site the working directory declares, then an Amplify outputs file, then the only
  signed-in site. Several signed-in sites with no choice is an error that lists them; the CLI
  never guesses. The tenant a site belongs to is published by the site itself in a second
  public file, so the person never types it. Nothing here touches a real site, browser,
  keychain or network.

  Scenario: One signed-in site is enough, with no outputs file anywhere
    Given the person is signed in to "a.anth.us" only
    And the working directory has no Amplify outputs file
    When a command asks for the site's GraphQL endpoint
    Then the endpoint is the one "a.anth.us" published

  Scenario: Nothing signed in and no file says to log in
    Given the person is signed in to no site
    And the working directory has no Amplify outputs file
    When a command asks for the site's GraphQL endpoint
    Then the command fails with a message that names "papyrus login"
    And the message does not tell a deployed site's editor to run a sandbox first

  Scenario: A site named on the command line beats everything the directory holds
    Given the person is signed in to "a.anth.us" and "b.anth.us"
    And the working directory has an Amplify outputs file for another backend
    When a command asks for the site's GraphQL endpoint after the person names "b.anth.us" with the leading site flag
    Then the endpoint is the one "b.anth.us" published

  Scenario: A site named by the site variable is the same choice
    Given the person is signed in to "a.anth.us" and "b.anth.us"
    When a command asks for the site's GraphQL endpoint after the person sets the site variable to "a.anth.us"
    Then the endpoint is the one "a.anth.us" published

  Scenario: A named site the person has not signed in to says how to sign in
    Given the person is signed in to "a.anth.us" only
    When a command asks for the site's GraphQL endpoint after the person names "c.anth.us" with the leading site flag
    Then the command fails with a message that names "papyrus login c.anth.us"

  Scenario: A named site that disagrees with the endpoint variable is refused
    Given the person is signed in to "a.anth.us" and "b.anth.us"
    And the endpoint variable names the backend of "b.anth.us"
    When a command asks for the site's GraphQL endpoint after the person names "a.anth.us" with the leading site flag
    Then the command fails with a message saying the endpoint variable names a different backend

  Scenario: Several signed-in sites and no choice is an error that lists them
    Given the person is signed in to "a.anth.us" and "b.anth.us"
    And the working directory has no Amplify outputs file
    When a command asks for the site's GraphQL endpoint
    Then the command fails with a message listing "a.anth.us" and "b.anth.us"
    And the message tells the person to name one with the leading site flag
    And no site was chosen

  Scenario: The site a checkout declares is used when the person is signed in to it
    Given the person is signed in to "a.anth.us" and "b.anth.us"
    And the working directory is the checkout of "b.anth.us"
    When a command asks for the site's GraphQL endpoint
    Then the endpoint is the one "b.anth.us" published

  Scenario: A checkout of a site the person has not signed in to is never answered with a different site
    Given the person is signed in to "a.anth.us" only
    And the working directory is the checkout of "b.anth.us"
    When a command asks for the site's GraphQL endpoint
    Then the command fails with a message that names "papyrus login b.anth.us"

  Scenario: A present outputs file is used when nothing was chosen
    Given the person is signed in to "a.anth.us" only
    And the working directory has an Amplify outputs file for another backend
    When a command asks for the site's GraphQL endpoint
    Then the endpoint is the one in the outputs file

  Scenario: An operator who chose IAM is never sent to a signed-in site
    Given the person is signed in to "a.anth.us" only
    And the operator chose the IAM lane
    And the working directory has no Amplify outputs file
    When a command asks for the site's GraphQL endpoint
    Then the command fails with a message that names "papyrus login"
    And no signed-in site was used

  Scenario: A process that is not the CLI never reads the sign-in registry
    Given the person is signed in to "a.anth.us" only
    And the process is a Lambda, which never installs the site selection
    When a command asks for the site's GraphQL endpoint
    Then no signed-in site was used

  Scenario: The bucket and identity pool of a file for another backend are not used for the chosen site
    Given the person is signed in to "a.anth.us" and "b.anth.us"
    And the working directory has an Amplify outputs file for another backend
    When the bucket and identity pool are read after the person names "b.anth.us" with the leading site flag
    Then neither is taken from that file

  Scenario: A signed-in editor needs no outputs file for the media bucket and identity pool of picture uploads
    Given the person is signed in to "a.anth.us" only
    And the working directory has no Amplify outputs file
    And "a.anth.us" publishes its media bucket and identity pool in its site file
    When the media bucket and identity pool are read
    Then they are the ones "a.anth.us" published

  Scenario: An explicit bucket and identity pool win over what the site publishes
    Given the person is signed in to "a.anth.us" only
    And "a.anth.us" publishes its media bucket and identity pool in its site file
    When the person passes a bucket and an identity pool of their own
    Then the bucket and identity pool used are the ones the person passed

  Scenario: A site that publishes neither gives a clear error that says what to pass
    Given the person is signed in to "a.anth.us" only
    And the working directory has no Amplify outputs file
    And "a.anth.us" publishes no site file
    When the media bucket and identity pool are required
    Then the bucket error names "a.anth.us" and says to pass "--bucket"
    And the identity pool error names "a.anth.us" and says to pass "--identity-pool-id"

  Scenario: A copy of the site file kept before the site published them is refreshed once
    Given the person is signed in to "a.anth.us" only
    And the CLI kept an older site file for "a.anth.us" that names a tenant only
    And "a.anth.us" publishes its media bucket and identity pool in its site file
    When the media bucket and identity pool are read
    Then they are the ones "a.anth.us" published

  Scenario: An operator who chose IAM never borrows a signed-in site's bucket or identity pool
    Given the person is signed in to "a.anth.us" only
    And the operator chose the IAM lane
    And "a.anth.us" publishes its media bucket and identity pool in its site file
    When the media bucket and identity pool are read
    Then neither is taken from that file

  Scenario: The tenant comes from the site the person is signed in to
    Given the person is signed in to "a.anth.us" only
    And "a.anth.us" publishes the tenant "machines-on-machines" in its site file
    When the person opens an authoring client
    Then the client is scoped to the tenant "machines-on-machines"
    And the person set no tenant variable and passed no tenant option

  Scenario: An operator on the IAM lane who names the site gets that site's tenant and host
    Given the person is signed in to "a.anth.us" only
    And "a.anth.us" publishes the tenant "machines-on-machines" in its site file
    And the operator chose the IAM lane
    When the operator opens an authoring client after naming "a.anth.us" with the leading site flag
    Then the client is scoped to the tenant "machines-on-machines"
    And the site in use is "a.anth.us"

  Scenario: A person who signed in before the site file existed does not have to sign in again
    Given the person is signed in to "a.anth.us" only
    And the CLI kept no site file for "a.anth.us"
    And "a.anth.us" publishes the tenant "machines-on-machines" in its site file
    When the person opens an authoring client
    Then the client is scoped to the tenant "machines-on-machines"
    And the CLI kept the site file for next time

  Scenario: An explicit tenant option beats the site's tenant
    Given the person is signed in to "a.anth.us" only
    And "a.anth.us" publishes the tenant "machines-on-machines" in its site file
    When the person opens an authoring client with the tenant option "other-tenant"
    Then the client is scoped to the tenant "other-tenant"

  Scenario: The tenant variable beats the site's tenant
    Given the person is signed in to "a.anth.us" only
    And "a.anth.us" publishes the tenant "machines-on-machines" in its site file
    And the person set the tenant variable to "other-tenant"
    When the person opens an authoring client
    Then the client is scoped to the tenant "other-tenant"

  Scenario: A site that has not been upgraded publishes no site file and nothing fails
    Given the person is signed in to "a.anth.us" only
    And "a.anth.us" publishes no site file
    When the person opens an authoring client
    Then the client has no tenant
    And nothing failed

  Scenario: A command that must read every row is not scoped to the site's tenant
    Given the person is signed in to "a.anth.us" only
    And "a.anth.us" publishes the tenant "machines-on-machines" in its site file
    When the person opens an authoring client for a command that reads every row
    Then the client has no tenant

  Scenario: A site that declares one publication in its site file is read as declaring it
    Given the person is signed in to "a.anth.us" only
    And "a.anth.us" publishes the tenant "machines-on-machines" and declares that it serves one publication
    When the CLI asks whether the site serves one publication
    Then the site is said to serve one publication

  Scenario: A site that publishes a tenant and says nothing about publications does not declare one
    Given the person is signed in to "a.anth.us" only
    And "a.anth.us" publishes the tenant "machines-on-machines" in its site file
    When the CLI asks whether the site serves one publication
    Then the site is not said to serve one publication

  Scenario: A copy of the site file kept before the declaration existed is refreshed once
    Given the person is signed in to "a.anth.us" only
    And the CLI kept an older site file for "a.anth.us" that names a tenant only
    And "a.anth.us" publishes the tenant "machines-on-machines" and declares that it serves one publication
    When the CLI asks whether the site serves one publication
    Then the site is said to serve one publication

  Scenario: A site that has not been upgraded declares nothing
    Given the person is signed in to "a.anth.us" only
    And "a.anth.us" publishes no site file
    When the CLI asks whether the site serves one publication
    Then the site is not said to serve one publication

  Scenario: An operator on the IAM lane who named no site never borrows a signed-in site's declaration
    Given the person is signed in to "a.anth.us" only
    And the operator chose the IAM lane
    And "a.anth.us" publishes the tenant "machines-on-machines" and declares that it serves one publication
    When the CLI asks whether the site serves one publication
    Then the site is not said to serve one publication

  Scenario: An operator on the IAM lane who names the site gets that site's one-publication declaration
    Given the person is signed in to "a.anth.us" only
    And the operator chose the IAM lane
    And "a.anth.us" publishes the tenant "machines-on-machines" and declares that it serves one publication
    When the CLI asks whether the site serves one publication after the operator names "a.anth.us" with the leading site flag
    Then the site is said to serve one publication

  Scenario: The site's vector index comes from its site file, for topics model on the signed-in lane
    Given the person is signed in to "a.anth.us" only
    And "a.anth.us" publishes its vector index in its site file
    When the vector index is read
    Then it is the one "a.anth.us" published

  Scenario: An operator on the IAM lane who names the site gets that site's vector index
    Given the person is signed in to "a.anth.us" only
    And the operator chose the IAM lane
    And "a.anth.us" publishes its vector index in its site file
    When the vector index is read after the operator names "a.anth.us" with the leading site flag
    Then it is the one "a.anth.us" published

  Scenario: An operator who named no site never borrows a signed-in site's vector index
    Given the person is signed in to "a.anth.us" only
    And the operator chose the IAM lane
    And "a.anth.us" publishes its vector index in its site file
    When the vector index is read
    Then no vector index is known

  Scenario: The sign-in file is not given any new field
    Given the person is signed in to "a.anth.us" only
    When the person asks which public files the CLI reads from "a.anth.us"
    Then the sign-in file is "/.well-known/papyrus-cli.json" and the site file is "/.well-known/papyrus-site.json"

  Scenario: An old CLI is told to upgrade when a command is unknown and the site is newer
    Given the person is signed in to "a.anth.us" only
    And "a.anth.us" publishes that it runs Papyrus 99.0.0
    When the person runs a command this CLI does not know
    Then the failure still says the command is unsupported
    And it names "a.anth.us" and version 99.0.0 and the upgrade command

  Scenario: An unknown command from a current CLI gets no hint
    Given the person is signed in to "a.anth.us" only
    And "a.anth.us" publishes that it runs Papyrus 0.0.1
    When the person runs a command this CLI does not know
    Then the failure says only that the command is unsupported

  Scenario: A version never fails a command
    Given the person is signed in to "a.anth.us" only
    And "a.anth.us" publishes no site file
    When the person runs a command this CLI does not know
    Then the failure says only that the command is unsupported

  Scenario: Logging in to a newer site warns that the CLI is older
    Given "a.anth.us" publishes login metadata and a site file saying it runs Papyrus 99.0.0
    When the person runs "papyrus login a.anth.us"
    Then the login succeeds
    And a warning on standard error says this CLI is older than "a.anth.us" and how to upgrade

  Scenario: The remote approval URL is shown at once even when output is redirected
    Given the person is signed in to no site
    When a remote login prints its approval URL
    Then the line was flushed immediately

  # The operator reference commands (list, show) pick local or cloud on their own. A signed-in editor has no endpoint
  # variable and no outputs file, so the signed-in site stands in for the endpoint; an operator on the IAM lane, or an
  # explicit backend, is untouched.

  Scenario: A signed-in editor with a local pod configured still gets the cloud backend without the backend flag
    Given the person is signed in to "a.anth.us" only
    And the working directory has no Amplify outputs file
    And a local pod is configured for the operator commands
    When an operator reference command picks its backend with no backend flag
    Then the backend is "cloud"

  Scenario: An operator on the IAM lane keeps the local backend
    Given the person is signed in to "a.anth.us" only
    And the operator chose the IAM lane
    And a local pod is configured for the operator commands
    When an operator reference command picks its backend with no backend flag
    Then the backend is "local"

  Scenario: An explicit backend flag beats the signed-in site
    Given the person is signed in to "a.anth.us" only
    And a local pod is configured for the operator commands
    When an operator reference command picks its backend with the backend flag "local"
    Then the backend is "local"
