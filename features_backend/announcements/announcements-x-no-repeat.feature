Feature: A draft does not repeat what the account already said about the same Story or concept
  An account that opens every post about a subject the same way trains its readers to stop reading. Before it drafts, the drafter reads back through the account's own sent
  Deliveries, newest first, through the account index, to the previous one about the same Story or the same concepts, and stops there: there is no fixed number of posts, and a
  Delivery that was never sent (a draft, a blocked one) was never said. The drafter is told what the account said, and the draft is checked against it: it may not open the way
  that post did (the hook, its first sentence) and may not repeat any of its sentences. Sentences are compared by their words, ignoring case, punctuation, links and hashtags.
  A draft that repeats only is written once more, with the model told what it repeated; if the second draft still repeats, the Delivery is blocked and asks once, like any check
  that fails. A Story about a subject the account has not posted about has nothing to repeat and no repeats check. Nothing here reaches X or a model: both are stand-ins.

  Background:
    Given a site whose quality floor is 3 stars
    And an X account "mom" is connected to the site
    And the announce agent may act without a person's release
    And the site announces Articles rated 5 stars, in Dry run
    And the mode is On
    And every Article published from now on is about the concept "secret-keeping"

  Scenario: A draft that opens the way the account's earlier post on the concept did is blocked
    Given the model drafts "Can a system keep a secret from itself?"
    And a 5-star Article is published
    And the X Delivery was sent and Caducus posted it for $0.01
    And the model drafts "Can a system keep a secret from itself? A new test says it can."
    When a 5-star Article is published
    Then the latest Article's X Delivery reads "Blocked: check failed: repeats: The draft opens the way the account's earlier post did: Can a system keep a secret from itself?"
    And the Announcement's flag says "The draft opens the way the account's earlier post did: Can a system keep a secret from itself?"

  Scenario: The drafter is told what the account already said
    Given the model drafts "Can a system keep a secret from itself?"
    And a 5-star Article is published
    And the X Delivery was sent and Caducus posted it for $0.01
    And the model drafts "Secrets, kept by machines, are the subject of a new test."
    When a 5-star Article is published
    Then the model was told what the account already said: "Can a system keep a secret from itself?"
    And the latest Article's draft passed its repeats check
    And the latest Article's draft recorded the earlier Delivery as the post it read

  Scenario: A repeated sentence that is not the hook is also refused
    Given the model drafts "Can a system keep a secret from itself? It is an old question."
    And a 5-star Article is published
    And the X Delivery was sent and Caducus posted it for $0.01
    And the model drafts "A new test asks something. It is an old question."
    When a 5-star Article is published
    Then the latest Article's X Delivery reads "Blocked: check failed: repeats: The draft repeats a sentence of the account's earlier post: It is an old question."
    And the Announcement's flag says "The draft repeats a sentence of the account's earlier post: It is an old question."

  Scenario: Case, punctuation and a hashtag do not hide a repeat
    Given the model drafts "Can a system keep a secret from itself?"
    And a 5-star Article is published
    And the X Delivery was sent and Caducus posted it for $0.01
    And the model drafts "can a system keep a SECRET from itself"
    When a 5-star Article is published
    Then the latest Article's X Delivery reads "Blocked: check failed: repeats: The draft opens the way the account's earlier post did: can a system keep a SECRET from itself"

  Scenario: A draft that repeats is written once more, and the second one goes out
    Given the model drafts "Can a system keep a secret from itself?"
    And a 5-star Article is published
    And the X Delivery was sent and Caducus posted it for $0.01
    And the model drafts in turn "Can a system keep a secret from itself?" and then "Whether a system can keep a secret from itself is the question."
    When a 5-star Article is published
    Then the model was asked 2 times for the latest Article
    And the latest Article's X Delivery reads "Ready"
    And the latest Article's draft passed its repeats check

  Scenario: A subject the account has not posted about has nothing to repeat
    Given the model drafts "Can a system keep a secret from itself?"
    And a 5-star Article is published
    And the X Delivery was sent and Caducus posted it for $0.01
    And every Article published from now on is about the concept "newsroom-tools"
    And the model drafts "Can a system keep a secret from itself?"
    When a 5-star Article is published
    Then the model was not told of an earlier post
    And the latest Article's draft has no repeats check
    And the latest Article's X Delivery reads "Ready"

  Scenario: A post that was never sent was never said
    Given the model drafts "Can a system keep a secret from itself?"
    And a 5-star Article is published
    And the model drafts "Can a system keep a secret from itself? Again."
    When a 5-star Article is published
    Then the model was not told of an earlier post
    And the latest Article's draft has no repeats check
