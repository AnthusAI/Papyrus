Feature: A wrapped command runs unchanged on the caller's own sign-in
  A command-line verb that wraps a function moves onto the caller's token by one declaration in a parity module. The function is not edited: it is given the
  caller's own client, what it prints comes back as the answer, and the command line prints the same bytes as before. The hosted tools refuse the flags that
  choose a sign-in or a backend, carry files in the answer, and answer a paging function in bounded batches.

  Scenario: The function runs on the caller's client and the answer carries what it printed
    Given the wrapped command "readers list-proposals" is moved onto the caller's token
    When a person whose site holds two proposals runs it with state "draft"
    Then the answer text is the line the function printed for the draft proposal
    And the adapter exit code is 0

  Scenario: Two callers in one process never share a client
    Given a wrapped function that prints the name of its client
    When the callers "tenant-a" and "tenant-b" each run it
    Then each answer names its own caller

  Scenario Outline: The hosted tools refuse the flags that choose a sign-in
    Given a wrapped function that declares the flag "<flag>"
    When a hosted caller gives "<flag>"
    Then the call is refused as not available on the hosted tools

    Examples:
      | flag     |
      | auth     |
      | backend  |
      | site     |
      | tenant   |
      | endpoint |
      | profile  |

  Scenario: A file input arrives as text and a file output comes back in the answer
    Given a wrapped function that upper-cases a source file into an output file
    When a hosted caller gives the body "hello"
    Then the answer holds the file "out" with the text "HELLO"

  Scenario: A function that pages answers one batch with a continue token
    Given a wrapped function that pages by next token
    When a hosted caller runs it with a limit of 100
    Then the answer holds 3 items and a continue token "3"
    And the answer says to continue with --after "3"

  Scenario: A function that does not page is refused as too long
    Given a wrapped function that runs longer than the hosted time limit
    When a hosted caller runs it
    Then the call is refused as running too long
