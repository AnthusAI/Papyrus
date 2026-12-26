Feature: A published Story is translated by an agent that revises it against the checks until it decides it is done
  The Story translation procedure (`papyrus.story.localize`) translates one published Story into one language per run, and the translator is an agent.
  It drafts only the blocks whose source changed. The deterministic checks (the parity rules, the glossary, names, numbers, links, structure, emphasis,
  the language's copy-edit policies) and the bilingual judge are its tools and its feedback: it is shown their findings, revises the blocks it judges
  wrong, may dismiss a finding it judges wrong for the text and says why, checks again, and itself decides when the translation is done. When it says
  done the code checks everything once more, and any finding that blocks and was neither fixed nor dismissed goes back to the agent as its next
  observation. A finding about what the translation must keep as the English has it (a link target, an image or figure directive, a protected attribute,
  the structure of the blocks) cannot be dismissed. Nobody in-house can review the translated languages, so there is no held and no failed translation,
  no review request was raised for the translation, and there is no number of rounds: the loop ends when the agent's done is accepted. Links, citations, code and fixed
  attributes such as an image's credit never reach the model: the system puts them back.

  The result is saved as a new, unpublished version of the Story's sibling lineage (`<story>--<language>`), written by AI, with the source
  version it came from and a provenance record: models, rule versions, every turn of the agent (the findings it was shown, its revisions, its dismissals with
  their reasons, its summary) and cost. Nothing is published, and the English Story is never changed except for advice about stock phrasing it shares
  with its translation. Spend is a budget, never a verdict: a run that reaches its budget waits, with every turn stored, and resumes where it stopped; cost
  above the learned prediction band is only recorded. The runner stops a run after the time limit it configured and passed into the run; a long translation
  stops itself safely before that, with every turn stored, and asks for its own next wake, which continues from the stored turns, so a long article never ends failed
  or timed out. The models are scripted here; nothing reaches a network.

  A run starts only from the desired-state record for its Story and language (LocalizationRequest, `{languageGroupId}#{language}`), which
  names the newest published source version to translate. `papyrus stories localizations create STORY --language TAG` asks the site to write it, and the site's own translation automation runs it;
  on a site that translates on publish the English publish writes the same record (story-localize-on-publish.feature), and `papyrus stories localize-all` writes it for every Story that lacks one (story-localize-all.feature). A run for an older source than the record names stops without writing anything, and every
  run records its outcome on the record.

  Background:
    Given the published English Story "story-waymo" version 3 in the Machines on Machines newsroom
    And a scripted translator, judge and agent for "es-419"
    And an editor asked for the "es-419" translation of "story-waymo"

  Scenario: The blurb and the cover picture alt text are translated with the title and the dek
    Given the English Story also has a blurb and a cover picture alt text
    When the translation run for "es-419" runs
    Then the run is saved
    And the version's blurb and cover picture alt text are the translated ones
    And its picture path and its references stay as written

  Scenario: A clean Story is saved as an unpublished translation with its provenance
    When the translation run for "es-419" runs
    Then the run is saved
    And a version of "story-waymo--es-419" exists written in "es-419" in the language group "story-waymo"
    And that version is unpublished, has no board stage and was written by "AI"
    And it names source version 3 and the source's content hash
    And its provenance names the models, the rule versions, the findings and the cost
    And the English Story's version is unchanged

  Scenario: The translation has its own address, and the original's stored picture
    Given the English Story has the stored picture "assets/waymo.png"
    When the translation run for "es-419" runs
    Then the saved translation's address is "bajan-los-choques-de-waymo" and not the English "waymo-crashes-fall"
    And the saved translation has the stored picture "assets/waymo.png", so it can be published

  Scenario: A later version of the translation keeps its address
    Given the translation run for "es-419" has finished
    When the English Story is republished as version 4 with one paragraph changed and the translation asked for again
    And the translation run for "es-419" runs
    Then the saved translation's address is "bajan-los-choques-de-waymo" and not the English "waymo-crashes-fall"
    And the Spanish lineage has 2 versions

  Scenario: The translator never sees a link target or an image credit
    When the translation run for "es-419" runs
    Then no text sent to the translator or the agent contains "https://example.test/report" or "Jane Doe"
    And the saved translation keeps the link target and the credit exactly as the English has them

  Scenario: A translator that damages a link is asked again and the damage is never saved
    Given the translator first answers "El ⟦1⟧informe abarca 12 ciudades." for "The [report]⟦1⟧ covers 12 cities." and is right when asked again
    When the translation run for "es-419" runs
    Then the translator was asked again about the link and told where the target belongs, without being shown the target
    And the saved translation has the link "informe" with its target and no stray address

  Scenario: A translator that misplaces a link target in a way with one right reading is not asked again
    Given the translator first answers "El [informe] ⟦1⟧ abarca 12 ciudades." for "The [report]⟦1⟧ covers 12 cities." and is right when asked again
    When the translation run for "es-419" runs
    Then the translator was not asked again about any block
    And the saved translation has the link "informe" with its target and no stray address

  Scenario: A translator that keeps getting a block wrong is asked again each time, and shown what it wrote
    Given the translator answers "El informe abarca 12 ciudades." for "The [report]⟦1⟧ covers 12 cities." twice and is right the third time
    When the translation run for "es-419" runs
    Then the translator was asked three times, each time as a new question, and shown its previous answer without the link target
    And the saved translation has the link "informe" with its target and no stray address

  Scenario: A translation a person saved the ordinary way keeps its alignment, so the next run keeps the person's wording
    Given the translation run for "es-419" has finished
    And a person saved the translation through the ordinary Story save with a rewritten dek
    When the English Story is republished as version 4 with one paragraph changed and the translation asked for again
    And the translation run for "es-419" runs
    Then exactly one block was sent to the translator
    And the dek is exactly as the corrector wrote it

  Scenario: A person's version with no provenance record has its alignment read back from its text
    Given the translation run for "es-419" has finished
    And a person saved the translation through the ordinary Story save with a rewritten dek
    And that save left no provenance record
    When the English Story is republished as version 4 with one paragraph changed and the translation asked for again
    And the translation run for "es-419" runs
    Then exactly one block was sent to the translator
    And the dek is exactly as the corrector wrote it

  Scenario: A caption that names the person its credit names does not stop the run
    Given the English Story's second paragraph says "::video{src='https://example.test/v' credit='Scott Manley' caption='Scott Manley on the report.'}"
    And the translator writes "::video{src='⟦1⟧' credit='⟦2⟧' caption='Scott Manley sobre el informe.'}" for the second paragraph
    When the translation run for "es-419" runs
    Then the run is saved
    And the saved translation says "credit='Scott Manley' caption='Scott Manley sobre el informe.'"
    And the translator was not asked again about any block

  Scenario: A certain repair is applied by code and checked against the English again
    Given the translator writes "86 %" where the English says "68 percent"
    When the translation run for "es-419" runs
    Then the saved translation says "68 %"
    And the agent was never asked to revise a block
    And the run is saved

  Scenario: A site that addresses readers as usted has its translation corrected by code, with no revision by the agent
    Given the site's "es-419" writing guidelines choose the register "usted"
    And the English Story's second paragraph says "Read [the source](https://example.test/source): OpenAI says the AI system improved."
    And the translator writes "[Lee la fuente]⟦1⟧: OpenAI dice que el sistema de AI mejoró." for the second paragraph
    When the translation run for "es-419" runs
    Then the saved translation says "[Lea la fuente](https://example.test/source)"
    And the saved translation says "el sistema de IA mejoró"
    And the saved translation says "OpenAI dice"
    And the agent was never asked to revise a block
    And the run is saved

  Scenario: A site that addresses readers as tu keeps its imperative, and the initialism is still corrected
    Given the English Story's second paragraph says "Read [the source](https://example.test/source): OpenAI says the AI system improved."
    And the translator writes "[Lee la fuente]⟦1⟧: OpenAI dice que el sistema de AI mejoró." for the second paragraph
    When the translation run for "es-419" runs
    Then the saved translation says "[Lee la fuente](https://example.test/source)"
    And the saved translation says "el sistema de IA mejoró"
    And the saved translation says "OpenAI dice"
    And the agent was never asked to revise a block

  Scenario: A revision that loses a fact is told to the agent by the next check
    The translator drops the attribution "the company says". The agent's first revision restores the attribution but also drops the hedge "may"; the
    next check says so, and the agent's second revision keeps both. Nothing is thrown back by code: the agent is shown what its revision did.
    Given the translator drops the attribution "the company says"
    And the agent's first revision also drops "may" and its second revision is right
    When the translation run for "es-419" runs
    Then the agent was shown the dropped attribution and then the dropped hedge
    And the saved translation says "pueden chocar un 68 % menos, según la empresa"
    And the provenance records both revisions
    And the run is saved

  Scenario: Done is checked before it is accepted
    Given the translator writes "varias ciudades" where the English says "12 cities"
    And the agent declares the translation done at once
    And the agent restores the number when the finding comes back
    When the translation run for "es-419" runs
    Then the agent was shown the missing number as its next observation
    And the run went on until the number was fixed
    And the saved translation says "12 ciudades"
    And the run is saved
    And no review request was raised for the translation

  Scenario: A paragraph the translator invents inside a note is found by the check of the whole text and fixed by the agent
    A note container is one block, and its own check can miss an extra paragraph inside it (the Spanish "can-a-system-keep-a-secret" was held on it); the check of the whole body does not, and
    the agent is shown that finding with the block it is in.
    Given the English Story has a note "Out of office." between its paragraphs
    And the block check does not see the structure inside a note, so only the check of the whole body does
    And the translator adds the paragraph "Un párrafo inventado." inside the note
    And the agent deletes any paragraph that is not in the English
    When the translation run for "es-419" runs
    Then the agent was shown the structure finding of the whole text, naming the note
    And the saved translation has the note without the invented paragraph
    And the run is saved

  Scenario: A structure finding cannot be dismissed
    Given the English Story has a note "Out of office." between its paragraphs
    And the block check does not see the structure inside a note, so only the check of the whole body does
    And the translator adds the paragraph "Un párrafo inventado." inside the note
    And the agent tries to dismiss the structure finding before it fixes the note
    And the agent deletes any paragraph that is not in the English
    When the translation run for "es-419" runs
    Then the dismissal was refused saying a finding about the whole text cannot be dismissed
    And the run did not end until the note was fixed
    And the saved translation has the note without the invented paragraph
    And the run is saved

  Scenario: A paragraph the block check does see is shown to the agent with the block
    Given the English Story has a note "Out of office." between its paragraphs
    And the translator adds the paragraph "Un párrafo inventado." inside the note
    And the agent deletes any paragraph that is not in the English
    When the translation run for "es-419" runs
    Then the saved translation has the note without the invented paragraph
    And the run is saved

  Scenario: A soft line break the translator turns into a blank line is put back by code
    A single newline inside a paragraph (a soft break) is one paragraph in the English. A translator often writes a blank line there, which makes two paragraphs and holds the translation (the held
    Spanish "can-a-system-keep-a-secret", whose "Out of Office" note joins two sentences by one newline). After the translation, and after each repair, code joins the two again with the same single newline, but
    only when the line structure of the two blocks lines up with certainty: the same number of lines, the same kind of line, and every blank line of the English a blank line of the translation. Only a machine-owned
    block is changed, and no check is loosened.
    Given the English Story has a note whose two lines "Out of office." and "Back on Monday." are joined by a single newline
    And the translator writes the two lines of the note as two paragraphs
    When the translation run for "es-419" runs
    Then the saved translation has the note with its two lines joined by a single newline
    And the agent was never asked to revise a block
    And the run is saved

  Scenario: A soft break is put back where the English has a blank line next to it
    Given the English Story has a note whose lines are "Out of office." and "Back on Monday." joined by a single newline, then a blank line, then "Thanks."
    And the translator writes each of the three lines of the note as its own paragraph
    When the translation run for "es-419" runs
    Then the saved translation has the first two lines joined by a single newline and the third after a blank line
    And the run is saved

  Scenario: A real extra paragraph beside a soft break is fixed by the agent
    Given the English Story has a note whose two lines "Out of office." and "Back on Monday." are joined by a single newline
    And the translator writes the two lines of the note as two paragraphs and adds the paragraph "Un párrafo inventado."
    And the agent rewrites the note with the English's line structure
    When the translation run for "es-419" runs
    Then the saved translation has the note with its two lines joined by a single newline
    And the agent was shown a structure finding for the note
    And the run is saved

  Scenario: Blocks without a soft break are unchanged
    Given the English Story has a note whose lines "Out of office." and "Back on Monday." are two paragraphs
    And the translator writes the two lines of the note as two paragraphs
    When the translation run for "es-419" runs
    Then the saved translation has the note with its two paragraphs as the translator wrote them
    And the run is saved

  Scenario: A doubly ambiguous line structure is not guessed by code and is fixed by the agent
    The English has a soft break and, elsewhere, a blank line. The translator has the same number of lines but breaks them somewhere else, so there is no certain line to join: code leaves the block as
    written, the structure check finds it, and the agent rewrites it.
    Given the English Story has a note whose lines "Out of office." and "Back on Monday." are joined by a single newline, then a blank line, then "Thanks." and "Bye." joined by a single newline
    And the translator writes the four lines of the note as one, a blank line, two joined by a single newline, a blank line, and one
    And the agent rewrites the note with the English's line structure
    When the translation run for "es-419" runs
    Then the agent was shown a structure finding for the note
    And the saved translation has the note with the English's line structure
    And the run is saved

  Scenario: A note the translator keeps as written needs no revision
    Given the English Story has a note "Out of office." between its paragraphs
    When the translation run for "es-419" runs
    Then the agent was never asked to revise a block
    And the run is saved

  Scenario: A glossary finding goes back to the translator, which fixes the block and checks again
    Given the English Story's second paragraph says "The U.S. report covers 12 cities."
    And the es-419 glossary renders "U.S." as "EE. UU."
    And the translator's first Spanish text for the second paragraph keeps "U.S."
    And the agent revises the second paragraph to use "EE. UU."
    When the translation run for "es-419" runs
    Then the agent was shown the glossary finding naming "EE. UU."
    And the agent revised that block and its next check showed no finding
    And the saved translation says "EE. UU."
    And the run is saved

  Scenario: The agent dismisses a finding it judges wrong, and the reason is recorded
    Given the bilingual judge reports that "abarca" is not the term for "covers"
    And the agent judges that report wrong because "abarca is the ordinary Spanish verb for covers"
    When the translation run for "es-419" runs
    Then the agent dismissed the judge's finding with that reason
    And the dismissal and its reason are in the run's provenance
    And the translation is saved
    And no review request was raised for the translation

  Scenario: A dismissal stands while its block's text does
    Given the bilingual judge reports that "abarca" is not the term for "covers"
    And the agent judges that report wrong because "abarca is the ordinary Spanish verb for covers"
    And the translation run for "es-419" has finished
    When the English Story is republished as version 4 with one paragraph changed and the translation asked for again
    And the translation run for "es-419" runs
    Then the agent was not shown the dismissed finding again
    And the newest provenance still carries the dismissal for that block
    And the run is saved

  Scenario: A dropped link cannot be dismissed
    Given the translation run for "es-419" has finished
    And an older translation of the second paragraph dropped its link
    When the English Story is republished as version 4 with one paragraph changed and the translation asked for again
    And the agent tries to dismiss the dropped link before it restores it
    And the translation run for "es-419" runs
    Then the dismissal was refused saying a links finding must be fixed
    And the run did not end until the link was restored
    And the saved translation has the link "informe" with its target and no stray address

  Scenario: A finding that is neither fixed nor dismissed brings the agent back
    Given the bilingual judge reports that "abarca" is not the term for "covers"
    And the agent declares the translation done at once
    And the agent judges that report wrong because "abarca is the ordinary Spanish verb for covers"
    When the translation run for "es-419" runs
    Then the agent was shown the judge's finding as its next observation
    And the run went on until the finding was dismissed

  Scenario: A translation an older release held is replaced by the next run, and its review request is closed as superseded
    Given the translation run for "es-419" has finished
    And an older release held that translation and raised an open flag review request for it
    When the English Story is republished as version 4 with one paragraph changed and the translation asked for again
    And the translation run for "es-419" runs
    Then the run is saved
    And the older release's review request is closed as superseded by the new version
    And no review request for the translation is open

  Scenario: Saving a translation closes every flag older runs raised on its lineage
    Given the translation run for "es-419" has finished
    And older releases held that translation three times and each raised its own open flag review request, and another lineage has one too
    When the English Story is republished as version 4 with one paragraph changed and the translation asked for again
    And the translation run for "es-419" runs
    Then all the flag review requests on "story-waymo--es-419" are closed as superseded
    And the other lineage's flag is still open

  Scenario: No translation is held or failed
    When the translation run for "es-419" runs
    Then the run's outcome is the translation the agent declared done
    And the provenance records the agent's summary and its turns
    And no review request was raised for the translation
    And the provenance has no held outcome

  Scenario: A reused draft with non-blocking findings goes through the agent loop
    An older release saved this translation from a draft it kept, and no agent was shown the findings left on it, none of which block. The English is
    unchanged, so every block is reused and nothing is translated, yet a finding no agent has seen for this text is work: the agent is shown it, may leave it, and then
    calls done.
    Given the English Story's second paragraph says "Many Americans say the report covers 12 cities."
    And the translator writes "Muchos estadounidenses dicen que el informe abarca 12 ciudades." for the second paragraph
    And the translation run for "es-419" has finished
    And an older release saved that translation with its findings never shown to an agent
    When the translation is asked for again by a newer release
    Then no block was sent to the translator
    And the agent was shown the name finding on the second paragraph, which does not block
    And the agent was asked for at least one turn and its done was accepted
    And the provenance says an agent reviewed the text
    And the findings it left are in the provenance as they were

  Scenario: A version already accepted by the agent with unchanged source is not re-reviewed
    The same text with the same findings, shown to an agent and accepted with its done, is not shown again: a newer release saves it again with no model call, and the new version records that it was reviewed.
    Given the English Story's second paragraph says "Many Americans say the report covers 12 cities."
    And the translator writes "Muchos estadounidenses dicen que el informe abarca 12 ciudades." for the second paragraph
    And the translation run for "es-419" has finished
    When the translation is asked for again by a newer release
    Then no block was sent to the translator
    And the agent was never asked for a turn
    And the provenance says an agent reviewed the text

  Scenario: Done is not accepted until the agent has seen every finding of the text as it is now
    A block the agent revised is a new text. Its findings that do not block are shown with the answer to a done that came before the agent checked it, so
    the agent has seen them; it may leave them and calls done again.
    Given the English Story's second paragraph says "Many Americans say the report covers 12 cities."
    And the translator writes "Many Americans dicen que el informe abarca 12 ciudades." for the second paragraph
    And the agent revises the second paragraph to say "Muchos estadounidenses dicen que el informe abarca 12 ciudades." and declares the translation done in the same turn
    When the translation run for "es-419" runs
    Then done was first refused only because the agent had not seen the finding of the revised text, and then accepted
    And the saved translation says "Muchos estadounidenses dicen que el informe abarca 12 ciudades."

  Scenario: A finished run whose translation no agent reviewed runs again, though its run key has not changed
    The run key names the procedure's version, and a Lambda bundle can report the same version in every release. A run that saved a translation no agent
    reviewed is therefore not finished: started again with the very same key, it reviews the translation instead of answering with the stored result.
    Given the English Story's second paragraph says "Many Americans say the report covers 12 cities."
    And the translator writes "Muchos estadounidenses dicen que el informe abarca 12 ciudades." for the second paragraph
    And the translation run for "es-419" has finished
    And an older release saved that translation with its findings never shown to an agent
    And the same release recorded its run as finished the same way
    When the same run is started again
    Then no block was sent to the translator
    And the agent was asked for at least one turn and its done was accepted
    And a new version of the translation is saved
    And the provenance says an agent reviewed the text

  Scenario: A previous version with no provenance record is translated fresh
    The pipeline before the agent loop saved versions with no provenance record, so there is no alignment to keep and no agent reviewed them. The run translates
    every block again and ends with the translation the agent declared done; it never stops on the missing record.
    Given the translation run for "es-419" has finished
    And the pipeline before provenance saved that translation with no provenance record
    When the translation is asked for again by a newer release
    Then every block was translated again
    And the run's outcome is the translation the agent declared done
    And the provenance says an agent reviewed the text

  Scenario: Running it twice does nothing the second time
    Given the translation run for "es-419" has finished
    When the same run is started again
    Then no model is called
    And no translation version is saved

  Scenario: Only what changed is translated again, and a person's wording is left alone
    Given the translation run for "es-419" has finished
    And a corrector rewrote the translated dek
    When the English Story is republished as version 4 with one paragraph changed and the translation asked for again
    And the translation run for "es-419" runs
    Then exactly one block was sent to the translator
    And the dek is exactly as the corrector wrote it

  Scenario: Stock phrasing is reported back on the English Story
    Given the English Story's second paragraph says "It is worth noting that the report covers 12 cities."
    And the translator keeps the stock phrase as "Cabe destacar que el informe abarca 12 ciudades."
    When the translation run for "es-419" runs
    Then the English Story's version carries advice for "es-419" naming the phrase "It is worth noting"

  Scenario: An outage stops the run and says so, and the next start continues
    Given the judging model cannot be reached
    When the translation run for "es-419" runs
    Then the run fails saying the model service could not be reached
    And no translation is saved
    When the judging model is back and the run starts again
    Then the translator is not called again
    And the run is saved

  Scenario: Reaching the budget pauses the run and it resumes where it stopped
    Given the translator writes "86 %" where the English says "68 percent"
    And the run's budget is already spent by the first translation
    When the translation run for "es-419" runs
    Then the run waits, saying its cost reached the budget
    And no translation is saved and no review request was raised for the translation
    And the request "story-waymo#es-419" is waiting
    When the budget is available again and the run starts again
    Then the translator is not called again
    And the run is saved
    And the run was never marked held or failed for its cost

  Scenario: A long translation reaches the runner's time window, stores its turns and finishes in a new wake
    Given the translation was requested through the automation "mom.story-localize" and asks for a clean result to be published
    And the runner stops a run 350 seconds after it starts and every turn of the agent takes 100 seconds
    And the agent needs 4 turns: it checks every block 3 times and then declares the translation done
    When the translation run for "es-419" runs
    Then the run stopped itself before the runner's limit, saying it continues in a new wake
    And its 3 turns are stored
    And no translation is saved
    And the request "story-waymo#es-419" is wanted again for a new wake, still naming its automation and its publish choice
    When the new wake starts and the runner gives it 840 seconds
    Then the translator is not called again
    And the agent was asked only for the turns that were missing
    And the translation run took 4 turns of the agent in all
    And no run ended failed or timed out
    And the request "story-waymo#es-419" is saved with the run's key

  Scenario: Cost above the learned prediction band never stops a run
    Given the learned band for "es-419" is far below what this run costs
    When the translation run for "es-419" runs
    Then the run is saved
    And the provenance records the cost and the band without a stop

  Scenario: The command writes the request and the run records its outcome on it
    Given nobody asked for a translation
    When an editor asks for the "es-419" translation of "story-waymo"
    Then the request "story-waymo#es-419" names source version 3 and is wanted
    When the translation run for "es-419" runs
    Then the request "story-waymo#es-419" is saved with the run's key

  Scenario: A run with no request translates nothing
    Given nobody asked for a translation
    When the translation run for "es-419" runs
    Then the run stops saying no translation is requested
    And no model is called for it

  Scenario: A run for an older source stops when a newer one is requested
    Given the English Story is republished as version 4 and the translation asked for again
    When a run started for version 3 runs
    Then the run stops saying a newer source is requested
    And no model is called for it

  Scenario: A Story republished while a run works is not overwritten by the older run
    Given the English Story is republished as version 4 while the version 3 run is translating
    When the translation run for "es-419" runs
    Then the run stops saying a newer source is requested
    And no translation is saved
    And the request "story-waymo#es-419" still names source version 4 and is wanted


  Scenario: A run that ends because the site refuses its save leaves its request failed, with the reason
    Given the site refuses to save the translation with "the site's gated write door refused the create of a Item"
    When the translation run for "es-419" runs
    Then the run failed
    And the request "story-waymo#es-419" is failed and says "the site's gated write door refused the create of a Item"

  Scenario: The cost prediction reads the runs of the procedure the named automation runs
    Given a site registered the translation procedure under its own key and an automation that runs it
    When a translation is planned or run for that automation
    Then the predicted cost comes from that procedure's measured runs, found through the automation's procedure key
    And a plan with no automation named predicts from no history
    And an automation that does not exist is refused naming it
