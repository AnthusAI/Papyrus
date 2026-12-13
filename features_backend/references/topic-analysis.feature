@backend @topic-analysis
Feature: Topic analysis for a chosen Section and period
  `topics model` records an analysis of a Section or the whole publication over a period and returns its run id at once; an operator fits it by hand until the shared job stack exists;
  `topics list`, `show` and `members` read the stored analysis. The fit runs Biblicus on the sampled References' summaries and their stored vectors (nothing is embedded), and the trend
  is computed here from the topic assignments. Nothing here touches production: the storage is in memory and the fit is a stand-in that returns what Biblicus would.

  Scenario: An agent with only MCP starts and reads an analysis
    Given a Section with sampled References and a stored fit
    When an agent asks "topics model --section security --period quarter"
    Then it gets a run id without waiting and the run is pending
    And when an operator fits the run, "topics list --run RUN" returns labelled topics with representative References
    And the fit was given the stored vectors and embedded nothing

  Scenario: A Section's topics are fitted on that Section alone
    Given a Section with sampled References and a stored fit
    When an agent asks "topics model --section security --period quarter"
    Then the recorded sample holds only that Section's References

  Scenario: Counts say they describe the sample
    Given a Section with sampled References and a stored fit
    When the run is fitted and listed
    Then every count reads "of the N sampled" with the fraction and the scope total

  Scenario: The analysis says which date placed each Reference
    Given a Section with sampled References, ten of which have no source publication date
    When the run is fitted and listed
    Then the analysis says 20 were placed by source date and 10 by arrival date

  Scenario: The trend is found inside the chosen period
    Given a fitted year analysis where one topic's members cluster in its last days
    Then that topic reports its window and corrected significance as rising
    And a steady topic shows no direction

  Scenario: This week and this year are separate analyses
    Given a Section with sampled References and a stored fit
    When an agent asks for the same Section for "week" and for "year"
    Then the two requests are two runs, each stored under its own parameters

  Scenario: The same question is not fitted twice
    Given a Section with sampled References and a stored fit
    When an agent asks "topics model --section security --period quarter" twice
    Then the second answer is the stored run and nothing new is written

  Scenario: Too few documents is said, not hidden
    Given a fit where most documents fall in the outlier topic
    Then the run ends "not enough to cluster" with its counts

  Scenario: Representative References are sampled members
    Given a Section with sampled References and a stored fit
    When the run is fitted and listed
    Then every representative Reference of a topic is one of its sampled members

  Scenario: Only a topic analysis is written
    Given a Section with sampled References and a stored fit
    When the run is fitted and listed
    Then nothing was written outside the topics folder of the site's storage

  Scenario: At the site's AI budget the fit waits
    Given a Section with sampled References and a stored fit
    And the site has reached its weekly AI budget
    When an agent asks "topics model --section security --period quarter"
    And an operator tries to fit the run
    Then no fit starts and the run stays pending with the reason
    And the label calls are counted in the ledger once when a fit does run

  Scenario: The label model is asked for the theme from several documents, not one event
    When a fit is configured
    Then the label model is shown 8 documents with the keywords and asked for the theme they share, never one document's event
