Feature: A newsroom editor can search X with the publication's existing connection
  The search does not post and does not give a credential to the caller.
  An admin opts in with a separate budget; the server refuses unauthorized or over-budget searches before contacting X.

  Scenario: A person sees only public posts and can replay the capture
    Given a dedicated site has an existing connected X account and a search cap for one page
    When a signed-in editor requests opportunities
    Then only a public author's post and an estimated-cost receipt are returned
    And X receives one fixed GET search without a second page

  Scenario: Agents and users from another tenant cannot spend the site's search allowance
    Given a dedicated site has an existing connected X account and a search cap for one page
    When a CLI credential, a reader, an IAM role, and a foreign editor try to search
    Then the search is refused without reserving money or touching X

  Scenario: The stored cap cannot be exceeded by another search
    Given a dedicated site has an existing connected X account and a search cap for one page
    When a signed-in editor requests opportunities twice
    Then the second search is stopped before contacting X

  Scenario: An agent cannot turn on or reprice paid discovery
    Given a dedicated site has an existing connected X account and a search cap for one page
    When an admin's CLI credential tries to change the stored search settings
    Then the search allowance and price are unchanged

  Scenario: A completed run leaves a receipt but not a copy of the posts
    Given a dedicated site has an existing connected X account and a search cap for one page
    And the site records search runs
    When a signed-in editor requests opportunities
    Then the run has status "completed" and shows no saved X content

  Scenario: An empty search is a distinct outcome
    Given a dedicated site has an existing connected X account and a search cap for one page
    And the site records search runs
    And X returns no posts for the query
    When a signed-in editor requests opportunities
    Then the run has status "empty" and shows no saved X content

  Scenario: A provider timeout leaves a failure and the amount already reserved
    Given a dedicated site has an existing connected X account and a search cap for one page
    And the site records search runs
    And X times out after the search budget was reserved
    When a signed-in editor requests opportunities
    Then the run has status "failed" and shows no saved X content

  Scenario: A run that cannot be recorded does not incur a provider charge
    Given a dedicated site has an existing connected X account and a search cap for one page
    And the site's search run store cannot start a run
    When a signed-in editor requests opportunities
    Then the search stops before any budget reservation or X request

  Scenario: Search history distinguishes exhaustion from a failed provider call
    Given a dedicated site has an existing connected X account and a search cap for one page
    And the site records search runs
    When a signed-in editor requests opportunities twice
    Then the second run records the budget refusal without making a second request

  Scenario: A failed receipt update does not send the search and records the allowance held
    Given a dedicated site has an existing connected X account and a search cap for one page
    And the site records search runs
    And the site's first reservation receipt update fails
    When a signed-in editor requests opportunities
    Then the editor sees that allowance was reserved without an X request
    And the failed receipt explains the reserved allowance and zero provider calls

  Scenario: If recovery also fails the editor still learns what happened to the allowance
    Given a dedicated site has an existing connected X account and a search cap for one page
    And the site records search runs
    And the site's first reservation receipt update fails
    And the site's receipt recovery write also fails
    When a signed-in editor requests opportunities
    Then the editor sees that allowance was reserved without an X request
    And the response says the receipt could not be saved

  Scenario: An editor can reopen recent search receipts without contacting X
    Given a dedicated site has an existing connected X account and a search cap for one page
    And the site records search runs
    And both recent and expired search receipts exist
    When a signed-in editor pages through search history
    Then only unexpired site receipts appear in latest-first order
    And an abandoned run appears interrupted without changing its saved status
    And reading history reads no provider content and contacts no X account

  Scenario: A history request cannot read another publication's data
    Given a dedicated site has an existing connected X account and a search cap for one page
    And the site records search runs
    When another site's editor, a reader and an agent try to read history
    Then all history requests are refused before opening the store

  Scenario: Disabling paid search leaves the four-run allowance history readable
    Given a dedicated site has an existing connected X account and a search cap for one page
    And the site records search runs
    When two searches complete, a third fails after reserving, and a fourth is refused under a 45-cent cap
    Then the editor can reopen all four receipts with paid search disabled and no additional X request

  Scenario: A run with no outcome becomes interrupted after the display grace period
    Given a dedicated site has an existing connected X account and a search cap for one page
    And the site records search runs
    When a run still has no outcome at 59 and 60 seconds
    Then the display changes from in progress to interrupted without retrying the run

  Scenario: A granted command line runs one search for an accepted Reference rated four or five stars
    Given a dedicated site has an existing connected X account and a search cap for one page
    And the site's signed-in command line has its own app client
    And an accepted Reference rated 4 stars was accepted 3 days ago
    And an admin granted their own signed-in command line the search
    When the granted command line searches for the Reference
    Then the answer is the public posts and a saved receipt, and X received one search

  Scenario: Only the admin's own granted command line can spend the allowance
    Given a dedicated site has an existing connected X account and a search cap for one page
    And the site's signed-in command line has its own app client
    And an accepted Reference rated 5 stars was accepted 1 days ago
    And an admin granted their own signed-in command line the search
    When an ungranted editor, another admin's command line, the hosted tools' client, a foreign site and a person without a grant try to search
    Then each is refused and nothing was reserved or sent to X

  Scenario: Repeating a request does not reserve money or reach X again
    Given a dedicated site has an existing connected X account and a search cap for one page
    And the site's signed-in command line has its own app client
    And an accepted Reference rated 4 stars was accepted 3 days ago
    And an admin granted their own signed-in command line the search
    When the granted command line sends the same request twice
    Then the repeat is refused naming the first run, and only one reservation and one X search were made

  Scenario: A new request after the allowance is used stops before X
    Given a dedicated site has an existing connected X account and a search cap for one page
    And the site's signed-in command line has its own app client
    And an accepted Reference rated 4 stars was accepted 3 days ago
    And an admin granted their own signed-in command line the search
    When the granted command line searches with a different request id after the allowance is used
    Then the second search is refused for the allowance without contacting X

  Scenario Outline: A Reference that is not accepted and rated four or five stars is refused first
    Given a dedicated site has an existing connected X account and a search cap for one page
    And the site's signed-in command line has its own app client
    And an accepted Reference rated <stars> stars was accepted <days> days ago
    And an admin granted their own signed-in command line the search
    When the granted command line searches for a Reference that does not qualify
    Then it is refused before anything is reserved or any request id is used

    Examples:
      | stars | days |
      | 3     | 2    |

  Scenario: An older Reference rated five stars can still be searched for
    Given a dedicated site has an existing connected X account and a search cap for one page
    And the site's signed-in command line has its own app client
    And an accepted Reference rated 5 stars was accepted 400 days ago
    And an admin granted their own signed-in command line the search
    When the granted command line searches for the Reference
    Then the answer is the public posts and a saved receipt, and X received one search

  Scenario: An admin revokes the command line without turning off the newsroom search
    Given a dedicated site has an existing connected X account and a search cap for one page
    And the site's signed-in command line has its own app client
    And an accepted Reference rated 4 stars was accepted 3 days ago
    And an admin granted their own signed-in command line the search
    When the admin turns the grant off
    Then the command line is refused and the newsroom editor can still search

  Scenario: A command line cannot grant itself access
    Given a dedicated site has an existing connected X account and a search cap for one page
    And the site's signed-in command line has its own app client
    And an accepted Reference rated 4 stars was accepted 3 days ago
    And an admin granted their own signed-in command line the search
    When the granted command line cannot grant itself or anyone else access
    Then the grant is unchanged

  Scenario: A provider refusal is shown in plain words and is not retried
    Given a dedicated site has an existing connected X account and a search cap for one page
    And X rate limits the search
    When a signed-in editor requests opportunities
    Then the editor is told X is rate limiting, with no provider text, and no second request was sent
