@checklist-gate
Feature: Every citation is checked before a Story publishes
  "Fact-check the draft" is a live, required step of the Story procedure, after the draft and before the copy edit. It is a standard agentic step: an agent
  (or a person) does the reading and the judging, and code proves what it can. For every source the draft cites, the checker confirms that the source
  really exists, quotes the line in it that supports each passage citing it, and looks for the most primary source there is (an official transcript, a
  government record, the original paper, the organization's own report) in place of a blog or a news write-up. A claim no source supports is fixed or
  cut before publishing.

  "papyrus stories citations worklist LINEAGE" returns the worklist as data: each cited source with its address and each cited passage with the sources it cites,
  every answer empty. "papyrus stories citations record LINEAGE" takes the filled-in answers as its body and checks them against the version's text and against each source as fetched. The quoted line
  must be in the source, word for word; a source that is gone fails; a site that refuses programs is read from the text the checker copied into the answers; a source
  that is not primary needs a note saying where the checker looked for a more primary one. Only a check with no finding is recorded on the version and
  closes the step, with each supporting line in the step's note. The step cannot be marked done by hand. A person can record an exception with a reason.

  The record is tied to the text it checked, so changing a sentence or a source address leaves the step open until the check is run again, and
  publishing judges the version being published. A picture is not text: adding a cover keeps the check. A Story published before the step existed is
  not marked as failing, but a revision of it is checked like any draft.

  Background:
    Given a Story at the "copywriting" stage
    And the current version is number 3 and the outline marker is on version 2
    And the draft reads "The order renames AI. It takes effect at once. [@order] Researchers disagree with the name. [@order; @paper]"
    And the draft cites "order" titled "Executive Order 14434" at "https://www.federalregister.gov/eo-14434"
    And the draft cites "paper" titled "How Long Until Human-Level AI?" at "https://example.org/paper.pdf"
    And the source at "https://www.federalregister.gov/eo-14434" reads "Sec. 2. Agencies shall use the term Super Intelligence in place of Artificial Intelligence. This order is effective immediately."
    And the source at "https://example.org/paper.pdf" reads "Most researchers we surveyed disagree with renaming the field; the name is widely seen as misleading."

  Scenario: Fact-check is a live step after the draft and is next once the draft exists
    Given an Assignment on the Story with a direction
    And the Assignment has a research packet
    And a finished check of the current version with no violation
    And the Story's checklist exists
    And the review step "coverage" is done with the note "Checked the archive."
    When the procedure is assessed
    Then the procedure step "fact_check" has the status "live"
    And the procedure step "fact_check" is "not_done"
    When the full procedure view of the Story is read
    Then the procedure output has a "next" line for "fact_check"

  Scenario: The worklist names every cited source and every cited passage
    When the checker asks for the worklist
    Then the worklist lists the source "order" at "https://www.federalregister.gov/eo-14434"
    And the worklist lists the source "paper" at "https://example.org/paper.pdf"
    And the worklist has the passage "p1" citing "order" reading "The order renames AI. It takes effect at once."
    And the worklist has the passage "p2" citing "order, paper" reading "Researchers disagree with the name."

  Scenario: A check that proves every citation is recorded and closes the step, with the supporting lines in its note
    Given the Story's checklist exists
    When the checker asks for the worklist
    And the checker confirms "order" exists as a primary "government record"
    And the checker confirms "paper" exists as a primary "original paper"
    And the checker quotes "Agencies shall use the term Super Intelligence in place of Artificial Intelligence" from "order" for "p1"
    And the checker quotes "Agencies shall use the term Super Intelligence" from "order" for "p2"
    And the checker quotes "Most researchers we surveyed disagree with renaming the field" from "paper" for "p2"
    And the checker records the answers
    Then the procedure command succeeded
    And the current version records a passing citation check of 2 passages and 2 sources
    And the checklist item "fact_check" is "done"
    And the checklist item "fact_check" was changed by the person "Editor"
    And the checklist item "fact_check" findings quote "Agencies shall use the term Super Intelligence in place of Artificial Intelligence" from "order" for "p1"
    And the checklist item "fact_check" findings say "[@paper] original paper, primary"

  Scenario: A procedure's agent records the check it did, and the step it fills is recorded by that agent
    Given the Story's checklist exists
    When the fact-check procedure asks for the worklist with its tool
    And the checker confirms "order" exists as a primary "government record"
    And the checker confirms "paper" exists as a primary "original paper"
    And the checker quotes "Agencies shall use the term Super Intelligence in place of Artificial Intelligence" from "order" for "p1"
    And the checker quotes "Agencies shall use the term Super Intelligence" from "order" for "p2"
    And the checker quotes "Most researchers we surveyed disagree with renaming the field" from "paper" for "p2"
    And the fact-check procedure records the answers with its tool as "Ruling fact checker"
    Then the tool reports the check passed and the step "step done"
    And the current version records a passing citation check of 2 passages and 2 sources
    And the checklist item "fact_check" is "done"
    And the checklist item "fact_check" was changed by the agent "Ruling fact checker"

  Scenario: A procedure's answers that do not hold record nothing and leave the step open
    Given the Story's checklist exists
    When the fact-check procedure asks for the worklist with its tool
    And the checker answers every source as a primary "government record"
    And the checker quotes "The order takes effect in thirty days" from "order" for "p1"
    And the checker quotes "Agencies shall use the term Super Intelligence" from "order" for "p2"
    And the checker quotes "Most researchers we surveyed disagree with renaming the field" from "paper" for "p2"
    And the fact-check procedure records the answers with its tool as "Ruling fact checker"
    Then the tool reports the check did not pass, finding "is not in the source's text" for "passage p1"
    And the current version records no citation check
    And the checklist item "fact_check" is "open"

  Scenario: A quoted line that is not in the source is refused and nothing is recorded
    Given the Story's checklist exists
    When the checker asks for the worklist
    And the checker answers every source as a primary "government record"
    And the checker quotes "The order takes effect in thirty days" from "order" for "p1"
    And the checker quotes "Agencies shall use the term Super Intelligence" from "order" for "p2"
    And the checker quotes "Most researchers we surveyed disagree with renaming the field" from "paper" for "p2"
    And the checker records the answers
    Then the procedure command was refused saying "did not pass"
    And the citation check found "is not in the source's text" for "passage p1"
    And the current version records no citation check
    And the checklist item "fact_check" is "open"

  Scenario: A passage with no supporting line is refused, so an unverifiable claim must be fixed or cut
    When the checker asks for the worklist
    And the checker answers every source as a primary "government record"
    And the checker quotes "Agencies shall use the term Super Intelligence" from "order" for "p1"
    And the checker quotes "Agencies shall use the term Super Intelligence" from "order" for "p2"
    And the checker records the answers
    Then the procedure command was refused saying "did not pass"
    And the citation check found "No supporting line is quoted from [@paper]" for "passage p2"

  Scenario: A source that is no longer at its address fails
    Given the source at "https://example.org/paper.pdf" answers 404
    When the checker asks for the worklist
    And the checker answers every source as a primary "original paper"
    And the checker quotes every passage correctly
    And the checker records the answers
    Then the procedure command was refused saying "did not pass"
    And the citation check found "the source is not there" for "source paper"

  Scenario: A source the checker has not confirmed exists fails
    When the checker asks for the worklist
    And the checker answers every source as a primary "government record"
    And the checker leaves "paper" unconfirmed
    And the checker quotes every passage correctly
    And the checker records the answers
    Then the procedure command was refused saying "did not pass"
    And the citation check found "has not confirmed the source exists" for "source paper"

  Scenario: A site that refuses programs is read from the text the checker gives
    Given the source at "https://example.org/paper.pdf" refuses programs with 403
    When the checker asks for the worklist
    And the checker answers every source as a primary "original paper"
    And the checker quotes every passage correctly
    And the checker records the answers
    Then the procedure command was refused saying "did not pass"
    And the citation check found "could not be read by a program" for "source paper"
    When the checker gives the text of "paper" reading "Most researchers we surveyed disagree with renaming the field; the name is widely seen as misleading."
    And the checker records the answers
    Then the procedure command succeeded
    And the current version records that "paper" was read from "checker-supplied text"

  Scenario: A source that is not primary needs a note on the search for a more primary one
    When the checker asks for the worklist
    And the checker answers every source as a primary "government record"
    And the checker says "paper" is a "news report" that is not primary, with no search note
    And the checker quotes every passage correctly
    And the checker records the answers
    Then the procedure command was refused saying "did not pass"
    And the citation check found "needs primarySearch" for "source paper"
    When the checker says "paper" is a "news report" that is not primary, having searched "The survey's authors published no paper or data; the lab's site and arXiv have nothing on it."
    And the checker records the answers
    Then the procedure command succeeded
    And the current version records a passing citation check of 2 passages and 2 sources

  Scenario: Answers made for other text are refused
    When the checker asks for the worklist
    And the checker answers every source as a primary "government record"
    And the checker quotes every passage correctly
    And the draft now reads "The order renames AI. [@order] Researchers disagree with the name. [@order; @paper]"
    And the checker records the answers
    Then the procedure command was refused saying "did not pass"
    And the citation check found "Ask for the worklist again" for "story"

  Scenario: The step cannot be marked done by hand
    Given the Story's checklist exists
    When I run "stories steps complete" with "story-1 --step fact_check --state done --note 'Looks right'"
    Then the procedure command was refused saying "Fact-check cannot be marked done by hand"
    And the procedure command was refused saying "papyrus stories citations worklist story-1"
    And the checklist item "fact_check" is "open"

  Scenario: Only a person records an exception
    Given the Story's checklist exists
    When an agent marks the step "fact_check" skipped with the reason "No time"
    Then the procedure command was refused saying "Only a person records an exception for Fact-check"
    When a person marks the step "fact_check" skipped with the reason "A poem with no factual claims"
    Then the checklist item "fact_check" is "skipped"

  Scenario: Publishing is refused until the citations are checked
    Given every required step except Fact-check is closed
    When the Story is published by an editor
    Then publishing was refused saying "Fact-check the draft (fact_check)"
    And publishing was refused saying "no citation check is recorded for this version"
    And publishing was refused saying "papyrus stories citations worklist story-1"

  Scenario: A checked Story publishes
    Given every required step except Fact-check is closed
    When the checker asks for the worklist
    And the checker answers every source as a primary "government record"
    And the checker quotes every passage correctly
    And the checker records the answers
    And the Story is published by an editor
    Then publishing succeeded

  Scenario: An agent with only the hosted tools completes the fact-check step end to end
    Given every required step except Fact-check is closed
    And the checker is an agent on the hosted tools named "Claude Code"
    When the checker asks for the worklist
    And the checker answers every source as a primary "government record"
    And the checker quotes every passage correctly
    And the checker records the answers
    Then the checklist item "fact_check" is "done"
    And the checklist item "fact_check" was changed by the agent "Claude Code"
    When the Story is published by an editor
    Then publishing succeeded

  Scenario: The same agent is told what to fix when an answer does not hold, and nothing is recorded
    Given every required step except Fact-check is closed
    And the checker is an agent on the hosted tools named "Claude Code"
    When the checker asks for the worklist
    And the checker answers every source as a primary "government record"
    And the checker quotes "The order takes effect in thirty days" from "order" for "p1"
    And the checker quotes "Agencies shall use the term Super Intelligence" from "order" for "p2"
    And the checker quotes "Most researchers we surveyed disagree with renaming the field" from "paper" for "p2"
    And the checker records the answers
    Then the answer lists a finding "is not in the source's text" for "passage p1"
    And the checklist item "fact_check" is "open"

  Scenario: Changing the text after the check blocks publishing, and adding a cover does not
    Given every required step is closed
    And the draft now reads "The order renames AI and bans it. [@order] Researchers disagree with the name. [@order; @paper]"
    When the Story is published by an editor
    Then publishing was refused saying "the text has changed since"
    Given every required step is closed
    And the editor adds a picture line to the top of the draft
    When the Story is published by an editor
    Then publishing succeeded

  Scenario: A person's exception lets the Story publish without a check
    Given every required step except Fact-check is closed
    When a person marks the step "fact_check" skipped with the reason "A poem with no factual claims"
    And the Story is published by an editor
    Then publishing succeeded

  Scenario: A Story published before the step existed has no failing item, and its revision is checked
    Given a Story at the "published" stage
    And the Story's checklist was made before the step "fact_check" existed
    When the checklist is brought up to date after a change
    Then the checklist has no item for "fact_check"
    Given a revision of the published Story is saved at the "copywriting" stage
    And every required step except Fact-check is closed
    When the Story is published by an editor
    Then publishing was refused saying "Fact-check the draft (fact_check)"

  Scenario: The console lists each claim's status, with the supporting line, and a changed sentence loses its status
    Given the Story's checklist exists
    When the checker asks for the worklist
    And the checker confirms "order" exists as a primary "government record"
    And the checker confirms "paper" exists as a primary "original paper"
    And the checker quotes "Agencies shall use the term Super Intelligence in place of Artificial Intelligence" from "order" for "p1"
    And the checker quotes "Agencies shall use the term Super Intelligence" from "order" for "p2"
    And the checker quotes "Most researchers we surveyed disagree with renaming the field" from "paper" for "p2"
    And the checker records the answers
    Then the claim "The order renames AI. It takes effect at once." is "checked" in the console
    And the claim "The order renames AI. It takes effect at once." shows the line "Agencies shall use the term Super Intelligence in place of Artificial Intelligence" from "[@order]"
    And the claim "Researchers disagree with the name." is "checked" in the console
    When the draft now reads "The order renames AI. It takes effect at once. [@order] Researchers disagree with the name and call it wrong. [@order; @paper]"
    And the checklist is brought up to date after a change
    Then the claim "The order renames AI. It takes effect at once." is "checked" in the console
    And the claim "Researchers disagree with the name and call it wrong." is "unchecked" in the console

  Scenario: Before any check every cited claim is unchecked in the console
    Given the Story's checklist exists
    When the checklist is brought up to date after a change
    Then the claim "The order renames AI. It takes effect at once." is "unchecked" in the console
    And the claim "Researchers disagree with the name." is "unchecked" in the console

  Scenario: A quote in Chinese is compared character by character, so a quote the source does not contain is refused
    Given the draft cites "plan" titled "新一代人工智能发展规划" at "https://www.gov.cn/plan"
    And the draft now reads "China's plan aims to lead the world in AI by 2030. [@plan]"
    And the source at "https://www.gov.cn/plan" reads "到2030年，人工智能理论、技术与应用总体达到世界领先水平。"
    When the checker asks for the worklist
    And the checker confirms "plan" exists as a primary "government record"
    And the checker quotes "中国将在二〇二五年禁止所有人工智能研究" from "plan" for "p1"
    And the checker records the answers
    Then the procedure command was refused saying "did not pass"
    And the citation check found "is not in the source's text" for "passage p1"
    When the checker quotes "人工智能理论、技术与应用总体达到世界领先水平" from "plan" for "p1"
    And the checker records the answers
    Then the procedure command succeeded
