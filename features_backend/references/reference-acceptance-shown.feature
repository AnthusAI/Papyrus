@backend @reference-acceptance-shown
Feature: An acceptance says whether the Cyclotron, a rule or a person made it, in every output
  A Reference stands accepted for one of several reasons: the Cyclotron was sure enough and nobody voted in the time editors take, a monitor delivers by
  a fixed rule and the match is the acceptance, a person accepted it (their own click, or an agent they told to), an agent accepted it on its own, a
  Reference was linked to a Story or concept, or a trusted import brought it in. The console already marks an automatic acceptance and its reason. The
  command line and MCP now say it too: "papyrus references show" carries an acceptance (automatic or a person's, which kind, who and when) beside the
  stored reason the router wrote, which names the confidence and the bar; "papyrus references list" marks each accepted row the same way and leaves the
  long reason to show. The answer comes from the actor kind recorded on the Reference, never from guessing at a name. Every path that accepts records its
  kind, so none reads as unknown: the router's Cyclotron pass records the Cyclotron, a rule delivery and a link record a rule, and a trusted import records
  the catalog. The backend is a fake.

  Scenario: Show says the Cyclotron accepted it, how sure it was and the bar it cleared
    Given a Reference the Cyclotron accepted automatically, 93% sure against a bar of 91%
    When an editor shows the Reference on the command line
    Then the acceptance is automatic, by the Cyclotron, recorded by "auto:cyclotron"
    And the stored reason names the 93.0% confidence and the 91.0% bar

  Scenario: Show says a person accepted it
    Given a Reference the editor "user:ada" accepted
    When an editor shows the Reference on the command line
    Then the acceptance is a person's, recorded by "user:ada"

  Scenario: A Reference nobody has accepted has no acceptance
    Given a pending Reference nobody has voted on
    When an editor shows the Reference on the command line
    Then the Reference has no acceptance

  Scenario: List marks each accepted row as automatic or a person's
    Given an accepted Reference the Cyclotron accepted automatically, one a person accepted and one still pending
    When an editor lists the References on the command line
    Then the automatic row says automatic by the Cyclotron and the person's row says person
    And the pending row has no acceptance
    And no row carries the long reason

  Scenario Outline: Every path that accepts records who decided
    When a Reference is accepted by <path>
    Then it records the actor kind "<kind>" and reads as <decider>
    And it is not counted as an editor's vote

    Examples:
      | path                                          | kind      | decider                     |
      | the Cyclotron's confidence on an unvoted item | cyclotron | automatic, by the Cyclotron |
      | a monitor's fixed rule on delivery            | rule      | automatic, by a rule        |
      | a link to a Story or concept                  | rule      | automatic, by a rule        |
      | a trusted import                              | catalog   | a catalog acceptance        |
