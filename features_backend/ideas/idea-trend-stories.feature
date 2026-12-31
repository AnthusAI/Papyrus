Feature: The idea pipeline drafts trend stories from the weekly knowledge snapshot
  Every week a site's knowledge run publishes a snapshot: which clusters and entities are rising, with their weekly item counts, and
  an archive of earlier weeks. The trend-story path turns that snapshot into story drafts. The signals (the rising clusters and
  entities) are picked without a model. One call to the repository's default model (GPT-6 Luna) writes each draft as single
  sentences, each naming the signals it rests on. A deterministic citation check then decides which drafts may be filed: every
  sentence must cite a signal that exists in the snapshot, and every number or date in it must appear in the signals it cites. A draft
  that fails is not filed and the run record says which sentence failed and why. A draft that passes is filed as a story draft
  idea in the draft state, proposed by AI, with the cited clusters and entities as its targets and a small chart spec of their
  weekly counts stored with it, so an editor approves the copy and the figure together. Nothing is approved, moved or published by the
  run. One soft review request covers the whole run. A dry run shows the drafts and the check without filing anything.
  The entities are chosen by how far their mentions rose above what their own earlier four weeks and the corpus's growth explain, not
  by raw counts, so a licence or a task that rises with the whole corpus is never the story (see idea-trend-quality.feature).
  A rising entity is also given the releases behind it: the items it was mentioned in during the last four weeks (up to five, newest
  first), each with its title, one-line summary, date and site address. A sentence may cite such an item as well as a signal, so a draft
  can tell what shipped and not only how many items there were. Numbers and dates in a sentence must come from the signals and items
  it cites, and the draft still needs two different signals.

  Background:
    Given a weekly knowledge snapshot for the week of "2026-10-19" with two named clusters and five entities
    And the site has the sections "Analysis" and "News"

  Scenario: The signals are the clusters and the entities that gained share, chosen without a model
    When the operator reads the signals of the snapshot
    Then the signals are the two clusters, then the two makers, the new concept and the concept that built up slowly
    And each signal names its weekly counts for the 8 weeks ending 2026-10-19

  Scenario: A draft whose sentences all cite signals in the snapshot is filed as an idea proposed by AI
    When the model drafts a trend story citing Hugging Face and Zed
    And the operator drafts trend stories and files them as ideas
    Then 1 trend draft is filed as an idea
    And the draft is proposed by AI and still at the idea stage
    And the idea targets the entities "maker--hugging-face" and "maker--zed"
    And every sentence of the draft is recorded with the signals it rests on
    And the model asked for was "gpt-6-luna"

  Scenario: The idea carries a chart spec drawn from the cited signal's weekly counts
    When the model drafts a trend story citing Hugging Face and Zed
    And the operator drafts trend stories and files them as ideas
    Then the idea evidence holds a line chart of Hugging Face with the counts 0, 1, 0, 1, 0, 1, 30, 2
    And the chart's weeks run from 2026-08-31 to 2026-10-19
    And the body lists the signals cited under the sentences that cite them

  Scenario: A sentence with no citation blocks the draft
    When the model drafts a trend story with a body sentence that cites nothing
    And the operator drafts trend stories and files them as ideas
    Then 0 trend drafts are filed
    And the run record says that sentence failed with "no_citation"

  Scenario: A citation of a signal that is not in the snapshot blocks the draft
    When the model drafts a trend story with a body sentence citing a signal that does not exist
    And the operator drafts trend stories and files them as ideas
    Then 0 trend drafts are filed
    And the run record says that sentence failed with "unknown_signal:S99"

  Scenario: A number the cited signals do not hold blocks the draft
    When the model drafts a trend story stating 40 items for Hugging Face
    And the operator drafts trend stories and files them as ideas
    Then 0 trend drafts are filed
    And the run record says that sentence failed with "number_not_in_cited_signals:40"

  Scenario: A draft that rests on one signal with two body sentences fails, and the run record keeps its text
    When the model drafts a trend story with two body sentences that cite one signal
    And the operator drafts trend stories and files them as ideas
    Then 0 trend drafts are filed
    And the run record says that sentence failed with "fewer_than_three_body_sentences"
    And the run record says that sentence failed with "fewer_than_two_signals_cited"
    And the failed draft in the run record keeps its headline, dek, body and citations

  Scenario: The run never approves, moves or publishes anything
    When the model drafts a trend story citing Hugging Face and Zed
    And the operator drafts trend stories and files them as ideas
    Then no idea is moved out of the idea stage
    And no request to publish trend ideas is made

  Scenario: One soft review covers the run
    When the model drafts a trend story citing Hugging Face and Zed
    And the operator drafts trend stories and files them as ideas with review requests
    Then one soft review "1 new trend story draft to review" is open for the run's batch
    And the review links the filed idea

  Scenario: A dry run shows the drafts and the check and files nothing
    When the model drafts a trend story citing Hugging Face and Zed
    And the model drafts a trend story with a body sentence that cites nothing
    And the operator dry-runs the trend drafts
    Then the dry run lists 1 draft that passed and 1 that failed the citation check
    And no idea is filed, no file is stored and no review is raised

  Scenario: A story draft Proposal with the same targets is not filed again
    Given an editor can read an earlier story draft Proposal with the same targets
    When the model drafts a trend story citing the two clusters
    And the operator drafts trend stories and files them as ideas
    Then 0 trend drafts are filed
    And the run record says the draft has the same targets as the earlier Proposal

  Scenario: An operator role files drafts under IAM
    Given the operator signs in with IAM and cannot read Proposals
    When the model drafts a trend story citing Hugging Face and Zed
    And the operator drafts trend stories and files them as ideas
    Then 1 trend draft is filed as an idea

  Scenario: An operator role dedupes against earlier story drafts through the operator read
    Given the operator signs in with IAM and cannot read Proposals
    And an earlier story draft Proposal with the same targets exists
    When the model drafts a trend story citing the two clusters
    And the operator drafts trend stories and files them as ideas
    Then 0 trend drafts are filed
    And the run record says the draft has the same targets as the earlier Proposal

  Scenario: The archive of the previous week adds a signal fact for each cluster
    Given the site publishes its snapshot as files with an archived earlier week in which "Decision models" held 17 items
    When the operator reads the signals of the snapshot
    Then the cluster "Decision models" carries the 17 items of the earlier archived week

  Scenario: a trend draft cites the releases behind a rising signal
    Given the site publishes the pages of the releases behind its rising entities
    When the operator reads the signals of the snapshot
    Then Hugging Face carries 2 releases from the last four weeks, newest first, each with a title, a summary, a date and a site address
    And Zed carries only the release inside the window and not the older one
    And the clusters carry no releases because the snapshot lists no members for them
    When the model drafts a trend story about the Zed-7B release that cites the release and the two entities
    And the operator drafts trend stories and files them as ideas
    Then 1 trend draft is filed as an idea
    And the model was shown the releases with their summaries and dates
    And the body marks the cited signals first and then the cited releases
    And the body lists the cited releases under "Sources" with their titles, dates and addresses
    And the idea targets the entities "maker--hugging-face" and "maker--zed"

  Scenario: A release date or number the cited release does not hold blocks the draft
    Given the site publishes the pages of the releases behind its rising entities
    When the model drafts a trend story that gives the Zed-7B release the date of another release
    And the operator drafts trend stories and files them as ideas
    Then 0 trend drafts are filed
    And the run record says that sentence failed with "number_not_in_cited_signals:2026-10-14"

  Scenario: Citing releases alone does not make a story about two signals
    Given the site publishes the pages of the releases behind its rising entities
    When the model drafts a trend story that cites two releases but only one signal
    And the operator drafts trend stories and files them as ideas
    Then 0 trend drafts are filed
    And the run record says that sentence failed with "fewer_than_two_signals_cited"

  Scenario: A site with hundreds of earlier stories still sends a request inside the limit, with the newest stories first
    Given the site has 400 earlier stories of 500 characters each
    When the model drafts a trend story citing Hugging Face and Zed
    And the operator drafts trend stories and files them as ideas
    Then 1 trend draft is filed as an idea
    And the model's request is within the 120000-character limit
    And the run record says the model saw only some of the 400 earlier stories

  Scenario: When the mission and policy leave room for few signals, the lowest-ranked signals are left out and named
    Given the site's policy is 112000 characters long
    When the operator drafts trend stories and files them as ideas
    Then the model's request is within the 120000-character limit
    And the run record names the lowest-ranked signals that were left out

