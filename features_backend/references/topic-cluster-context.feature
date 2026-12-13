@backend @topic-cluster-context
Feature: Cluster context for the pending pile
  A pending Reference that falls in a cluster of our accepted References, above all one holding our own well-rated published Stories, is much more likely to be accepted. `topics context`
  places each pending Reference into the clusters of a finished analysis and records what else is in each cluster, so the Cyclotron can be given it. It makes no score and calls no model.

  Scenario: A pending Reference inside a cluster, and one outside every cluster
    Given a finished analysis with a cluster of 3 accepted References and 2 pending References, one near the cluster and one far from it
    When an agent calls "topics context"
    Then the near pending Reference is inside the cluster and the far one is outside every cluster

  Scenario: One outlier member does not stretch a cluster's reach
    Given a cluster of 5 close accepted References and 1 outlier, and a pending Reference between the close ones and the outlier
    When an agent calls "topics context"
    Then the pending Reference is outside every cluster because the outlier does not set the cluster's reach

  Scenario: The cluster lists its published Stories with their stars
    Given a cluster whose members are linked to a published 4-star Story and to a draft Story
    When an agent calls "topics context"
    Then the cluster lists the published Story with 4 stars and not the draft

  Scenario: A pending Reference already placed is not read again
    Given a finished analysis with a cluster of 3 accepted References and 2 pending References, one near the cluster and one far from it
    When an agent calls "topics context" twice
    Then the second call read no pending Reference vector and no cluster member vector

  Scenario: A Reference with no vector yet is tried again next time
    Given a pending Reference with no summary vector
    When an agent calls "topics context"
    Then it is counted as without a vector and is not placed

  Scenario: An item inside a cluster is told its cluster, the published Stories with stars, and the counts
    Given a stored context with a cluster that has a published 4-star Story, 12 accepted References and 3 pending
    When the context text is written for an item vector inside that cluster
    Then it names the cluster, lists the Story with 4 stars, and gives 12 accepted and 3 pending

  Scenario: An item outside every cluster is told so
    Given a stored context with a cluster that has a published 4-star Story, 12 accepted References and 3 pending
    When the context text is written for an item vector far from every cluster
    Then it says the item is outside every cluster of our accepted References

  Scenario: A long Story list is cut to the Cyclotron's request budget and says how many more
    Given a stored context whose cluster has 200 published Stories
    When the context text is written with a small budget
    Then the text fits the budget and ends its Story list with "more"
