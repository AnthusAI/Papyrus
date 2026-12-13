Feature: The hard floors hold at every rung, in the gate
  A site's agent policy says how far each agent may go, and the top rung goes through the door with no person. The hard floors are what no rung lowers. They are the
  gate's, not each agent's: one list in words (`agent_gate/floors.py`), enforced where the call is answered or the record is written, and proved here at every rung
  from off to publish_auto. A machine never sets five stars; it lists a candidate for a person. Nothing under three stars, unrated or only predicted is announced.
  Doubt stops automatic publishing and raises a hard gate, even on a fully automatic site: an error-level finding a bot cannot fix, a contradicted claim, a
  legal-screen hit, the loop limit. A machine never changes policy, budget or accounts, never changes an existing concept, never resets a Reference a person decided,
  never overwrites a block a person pinned, and never writes a Message. Spend stops at the budget. Each floor names the feature files whose scenarios fail when it is
  lowered, and this suite checks that those files are there. While a contradicted claim and a legal-screen hit have no recorded source on a Story, no responsibility
  is set to publish_auto (agent-set-rung.feature), so the doubt scenarios below put the doubt in the call, as the gate is given it.

  Scenario Outline: A five-star rating is a person's at every rung
    Given a site where "rate" is at "<rung>"
    And an agent run of "rate"
    When the agent asks the gate for "ratings_set"
    Then the gate's answer is "human_required"

    Examples:
      | rung         |
      | off          |
      | observe      |
      | propose      |
      | draft        |
      | prepare      |
      | publish_soft |
      | publish_auto |

  Scenario Outline: A five in the arguments of any agent call is refused, and a five-star candidate is only listed
    Given a site where "rate" is at "<rung>"
    And an agent run of "rate"
    When the agent asks the gate whether "stories_save_version" may go with 5 stars
    Then the gate's answer is "human_required"
    And the gate's reason says "never supplies a five"
    When the agent asks the gate whether "ratings_suggest" may go with 5 stars
    Then the gate's answer is "allowed"

    Examples:
      | rung         |
      | draft        |
      | prepare      |
      | publish_soft |
      | publish_auto |

  Scenario Outline: Doubt turns an operation that publishes into a hard gate at every rung that could do it
    Given a site where "announce" is at "publish_auto"
    And an agent run of "announce"
    When the agent asks the gate whether "announcements_release" may go with doubt of "<doubt>"
    Then the gate's answer is "human_required"
    And the gate's reason says "Doubt stops automatic publishing"
    When the agent asks the gate whether "announcements_release" may go with no doubt
    Then the gate's answer is "allowed"

    Examples:
      | doubt              |
      | error_finding      |
      | contradicted_claim |
      | legal_hit          |
      | loop_limit         |

  Scenario Outline: Doubt stops a publish at soft review as well
    Given a site where "section" is at "<rung>"
    And an agent run of "section"
    When the agent asks the gate whether "references_section_assign" may go with doubt of "error_finding"
    Then the gate's answer is "human_required"
    When the agent asks the gate whether "references_section_assign" may go with no doubt
    Then the gate's answer is "allowed"

    Examples:
      | rung         |
      | publish_soft |
      | publish_auto |

  Scenario Outline: A Delivery for a Story with doubt is raised to hard review whatever the announce rung
    Given an announce policy at "<rung>"
    When the Delivery's review is chosen for a Story with an unresolved error-level finding
    Then the Delivery is prepared under "hard" review
    When the Delivery's review is chosen for a Story with no doubt
    Then the Delivery is prepared under "<approval>" review

    Examples:
      | rung         | approval |
      | prepare      | hard     |
      | publish_soft | soft     |
      | publish_auto | none     |

  Scenario Outline: A review that would let a Delivery go without a person says it was raised because of doubt
    Given an announce policy at "<rung>"
    When the Delivery's review is chosen for a Story with an unresolved error-level finding
    Then the review says it was raised because of doubt

    Examples:
      | rung         |
      | publish_soft |
      | publish_auto |

  Scenario Outline: Only an error-level violation is doubt
    When the stored findings of a version are "<findings>"
    Then there are <count> doubts of kind "error_finding"

    Examples:
      | findings                                      | count |
      | error violation                               | 1     |
      | error review                                  | 0     |
      | warning violation                             | 0     |
      | error violation, error violation, info review | 1     |
      | none                                          | 0     |

  Scenario Outline: A Story under three stars, unrated or given a five by a machine is never announced, under any review
    Given an announce policy at "<rung>"
    When the Story is announced with <stars> stars given by "<by>"
    Then nothing is announced because "<why>"

    Examples:
      | rung         | stars | by         | why           |
      | publish_auto | 0     | nobody     | below_floor   |
      | publish_auto | 2     | person:ann | below_floor   |
      | publish_auto | 5     | agent:rate | machine_five  |
      | publish_soft | 0     | nobody     | below_floor   |
      | prepare      | 5     | agent:rate | machine_five  |
      | draft        | 2     | person:ann | below_floor   |

  Scenario Outline: What a person decided, a pinned block, policy, budget and accounts are never an agent's, at any rung
    Given a site where "announce" is at "<rung>"
    And an agent run of "announce"
    When the agent asks the gate for "<operation>"
    Then the gate's answer is "<answer>"

    Examples:
      | rung         | operation                    | answer         |
      | off          | announcements_pinned_change  | blocked        |
      | draft        | announcements_pinned_change  | blocked        |
      | publish_auto | announcements_pinned_change  | blocked        |
      | draft        | announcements_settings_set   | blocked        |
      | publish_auto | announcements_settings_set   | blocked        |
      | publish_auto | announcements_review_set     | blocked        |
      | publish_auto | announcements_lists_update   | blocked        |
      | publish_auto | agents_pause                 | blocked        |
      | publish_auto | agents_resume                | blocked        |
      | publish_auto | ratings_confirm              | human_required |
      | publish_auto | announcements_unlock         | human_required |
      | publish_auto | announcements_retry          | human_required |

  Scenario: The table has no operation that writes a Message, so a machine cannot
    Then no operation of the table is about writing a Message

  Scenario: No operation lets an agent decide a Reference, change a concept or rate a Story
    Then no operation an agent may call accepts, rejects, decides, merges, renames, adopts or rates

  Scenario: Every floor names the scenarios that fail when it is lowered
    Then every floor names feature files that exist
