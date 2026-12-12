Feature: The post-deploy render runs only when it could write different pages
  Every Amplify deploy used to re-render the whole published site, about nine minutes of a twenty-four minute build on Machines on Machines, even
  when it wrote nothing. The render is a CloudFormation custom resource, and CloudFormation calls a resource only when one of its properties
  changed. The deploy token is now a fingerprint (a content hash) of everything the render reads: the code the render runs (the functions it
  can run, not the whole modules they sit in), the site's files (projector, templates, styles, brand pack), the publication settings, the public origin and the plugins.
  A release that changes only a command or an agent does not render the site again. A build id is not one of them. A rollback has no
  order to read in a hash, so it is recognised by the status of the stack that is running it, and still renders nothing and succeeds.

  Background:
    Given a site whose static directory holds "projection.json" and "css/site.css"

  Scenario: Two builds of the same inputs give the resource identical properties
    When build 41 and build 42 are fingerprinted with the same inputs
    Then the resource properties of both builds are identical
    And the deploy token starts with "fp-" and holds no build id

  Scenario Outline: A change to anything the render reads changes the token
    When build 41 is fingerprinted, then the inputs change by <change> and build 42 is fingerprinted
    Then the deploy tokens differ

    Examples:
      | change                           |
      | the site's stylesheet            |
      | the site's projection.json       |
      | a new template file              |
      | the code of the content actions  |
      | the publication's cache settings |
      | the public origin of the site    |
      | an enabled plugin                |

  Scenario: A rollback to the previous fingerprint renders nothing and succeeds
    Given the deploy token of the previous deploy was "fp-bbbbbbbbbbbbbbbbbbbb"
    And the stack that runs the update is "UPDATE_ROLLBACK_IN_PROGRESS"
    When CloudFormation updates the render resource to the token "fp-aaaaaaaaaaaaaaaaaaaa" and the render function fails
    Then the resource update succeeds without invoking the render function

  Scenario: A deploy that changes the fingerprint renders, and a failed render still fails the deploy
    Given the deploy token of the previous deploy was "fp-aaaaaaaaaaaaaaaaaaaa"
    And the stack that runs the update is "UPDATE_IN_PROGRESS"
    When CloudFormation updates the render resource to the token "fp-bbbbbbbbbbbbbbbbbbbb" and the render function fails
    Then the resource update fails with the render function's error

  Scenario: The first deploy after the fingerprint was introduced renders and is not taken for a rollback
    Given the deploy token of the previous deploy was "job-120"
    And the stack that runs the update is "UPDATE_IN_PROGRESS"
    When CloudFormation updates the render resource to the token "fp-aaaaaaaaaaaaaaaaaaaa" and the render function succeeds
    Then the render function was invoked once

  Scenario: The first deploy after the change renders even when the stack status cannot be read
    Given the deploy token of the previous deploy was "job-120"
    And the stack status cannot be read
    When CloudFormation updates the render resource to the token "fp-aaaaaaaaaaaaaaaaaaaa" and the render function succeeds
    Then the render function was invoked once

  Scenario: A fingerprint made only of digits is never compared as a number
    Given the deploy token of the previous deploy was "fp-99999999999999999999"
    And the stack that runs the update is "UPDATE_IN_PROGRESS"
    When CloudFormation updates the render resource to the token "fp-11111111111111111111" and the render function succeeds
    Then the render function was invoked once

  Scenario: A rollback onto an old numbered token is still recognised when the status cannot be read
    Given the deploy token of the previous deploy was "job-9"
    And the stack status cannot be read
    When CloudFormation updates the render resource to the token "job-8" and the render function fails
    Then the resource update succeeds without invoking the render function

  Scenario: A Papyrus version bump that does not touch render code leaves the deploy render's properties unchanged
    Given Papyrus 5.1.0 whose render code is "RENDER = 1"
    When a site built on Papyrus 5.1.0 and a site built on Papyrus 5.2.0 with the same render code are fingerprinted
    Then the resource properties of both builds are identical

  Scenario: A Papyrus release that changes render code changes the deploy render's properties
    Given Papyrus 5.1.0 whose render code is "RENDER = 1"
    When a site built on Papyrus 5.1.0 and a site built on Papyrus 5.2.0 whose render code is "RENDER = 2" are fingerprinted
    Then the deploy tokens differ

  Scenario Outline: A Papyrus release that changes only code the render never runs leaves the deploy render's properties unchanged
    Given Papyrus 5.1.0 whose render code is "RENDER = 1"
    When a site built on Papyrus 5.1.0 and a site built on Papyrus 5.2.0 in which "<module>" differs are fingerprinted
    Then the resource properties of both builds are identical

    Examples:
      | module                                  |
      | papyrus_content/commands.py             |
      | papyrus_content/announcements_agent.py  |

  Scenario Outline: A Papyrus release that changes code the render runs changes the deploy render's properties
    Given Papyrus 5.1.0 whose render code is "RENDER = 1"
    When a site built on Papyrus 5.1.0 and a site built on Papyrus 5.2.0 in which "<module>" differs are fingerprinted
    Then the deploy tokens differ

    Examples:
      | module                                       |
      | papyrus_content/render.py                    |
      | papyrus_content/projection/deploy_render.py  |

  Scenario Outline: A Papyrus release that adds a function the render never calls to a module the render loads leaves the properties unchanged
    The render loads the module, but only the functions it names are code the render runs: a helper added for another task, or a message only the command
    line prints, does not make the site render again (Machines on Machines rendered for 7.5 minutes on 5.179.1 for such a change).

    Given Papyrus 5.1.0 whose render code is "RENDER = 1"
    When a site built on Papyrus 5.1.0 and a site built on Papyrus 5.2.0 in which "papyrus_content/render.py" also holds the function "<name>" are fingerprinted
    Then the resource properties of both builds are identical

    Examples:
      | name                    |
      | attach_preview_for      |
      | upgrade_hint            |

  Scenario: A package without the shipped render-code hash renders on every version
    Given Papyrus 5.1.0 whose render code is "RENDER = 1"
    When a site built on Papyrus 5.1.0 and a site built on Papyrus 5.2.0 with the same render code are fingerprinted, and neither package ships the hash
    Then the deploy tokens differ
