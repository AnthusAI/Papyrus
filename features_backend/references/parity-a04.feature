Feature: Reference duplicates, predictions and reviews of curation run on the caller's own sign-in
  Eight references verbs run from the command line and from the hosted papyrus tools with no AWS login. Both go through the same function and answer the same.
  An editor reads and reviews curation; an admin settles a classification prediction, retires and queues; an agent doing an admin write names whose instruction it followed.

  Scenario: An editor lists duplicates and both surfaces answer the same
    Given a signed-in editor on a site with two References that share an address
    When the A04 editor runs "references list-duplicates" from the command line and from the hosted tool
    Then both answers are the same and count two References

  Scenario: An editor is refused an admin verb
    Given a signed-in editor on a site with two References that share an address
    When the A04 editor tries "references queue-predictions" on the hosted tool
    Then the A04 call is refused as for the admin group

  Scenario: An editor's review of curation names the signed-in person
    Given a signed-in editor on a site with two References that share an address
    When the editor accepts the Reference "r1" on the hosted tool
    Then the site's own review mutation received the accept
