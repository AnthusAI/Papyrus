Feature: A whole site is translated by one command, and only what remains is done
  `papyrus stories localize --all` finds every published Story written in the site's primary language that has no up-to-date translation in a language
  (or in every enabled language), runs the registered translation procedure for each, and prints one row per Story and language: saved, failed, stopped
  (a run that waits for budget) or up to date, with its cost. A translation is up to date when its desired-state record names this very text of the Story
  and its run finished. There is no held translation: a translation an older release saved as held is not a finished translation, so it is
  planned as to do like a Story never translated, and its run ends with the translation the translator agent declared done. The command reads the published summaries once and the desired-state records
  through their state index, never a table per Story, and never runs a Story that is already done, so running it again does only what remains.

  A failure is that Story's row and nothing else: the other Stories go on, and the command exits with a failure that says to run it again. With
  `--publish-clean` the translations whose run saved are published through the ordinary publish path, and nothing else is: never one an older release
  held, never one whose original is no longer published at the text it was translated from, never one in a language the site does not
  write in. A dry run predicts each Story's cost from the measured runs of the procedure and writes nothing. With `--automation` the command only queues
  the work for the site's own runner (the dispatcher of translate on publish) and nothing waits.

  On a tenant backend (every Papyrus site) a published row stores its language group with the tenant's prefix (`machines-on-machines#story-a`) while
  the Story's lineage and the desired-state records use the bare lineage; the survey compares them with the prefix removed.

  Background:
    Given a site written in "en" that also writes in "es-419"
    And the published English Stories "story-a", "story-b", "story-c", "story-d" and "story-e"
    And "story-a" has a saved Spanish translation of its published text
    And "story-c" has a Spanish request for an older text
    And "story-d" has a Spanish translation that an older release held
    And "story-e" is marked do not localize

  Scenario: The command finds exactly the Stories with no up-to-date translation
    When the whole site is surveyed for "es-419"
    Then "story-a" is up to date
    And "story-b" is to do because nothing was ever requested
    And "story-c" is to do because its request is for older text
    And "story-d" is to do, because an older release held its translation
    And "story-e" is not listed
    And the Spanish translations themselves are not listed as Stories to translate
    And the survey read the published summaries once and the requests through their state index, never a table per Story

  Scenario: A version saved without an agent review is not up to date
    A translation is finished when an agent was shown every finding of its text, not only when a run saved it. A version an older release saved from a draft it
    kept (the English unchanged) never reached the agent, though findings were left. Its own record says so, so the survey plans it again, with no list of
    Stories and no migration. The version's own row is read through the lineage index, one read for each Story with a finished request.
    A version with no provenance record at all was made by the old pipeline, before the agent loop existed: no agent reviewed it, and it does not stop the plan
    for the others. A person's copy is never planned again.
    Given the published English Stories "story-j", "story-k", "story-l", "story-m", "story-n" and "story-o"
    And "story-j" has a Spanish translation saved without an agent shown its findings
    And "story-k" has a Spanish translation saved before reviews were recorded, whose agent took 7 turns
    And "story-l" has a Spanish translation saved before reviews were recorded, with no agent turn and a finding left
    And "story-m" has a Spanish translation saved before reviews were recorded, with no agent turn and no finding left
    And "story-n" has a Spanish translation a person wrote
    And "story-o" has a Spanish translation the old pipeline saved, with no provenance record
    When the whole site is surveyed for "es-419"
    Then "story-j" is to do, because no agent was shown its findings
    And "story-k" is up to date
    And "story-l" is to do, because no agent was shown its findings
    And "story-m" is up to date
    And "story-n" is up to date
    And "story-o" is to do, because no agent was shown its findings
    And the survey read the published summaries once and the requests through their state index, never a table per Story

  Scenario: Stories whose stored language group carries the tenant prefix are found
    Given the stored language group of every published row is the tenant prefix and the Story's lineage
    When the whole site is surveyed for "es-419"
    Then "story-b" is to do because nothing was ever requested
    And "story-a" is up to date
    And "story-b" is listed exactly once

  Scenario: A translation an older release held is translated again, whatever its request record says
    An older release saved a translation as held when a check found an error and waited for a person, which nobody in-house can be for Spanish and Chinese.
    That is not a finished translation. The request record can say the run started, was written again, or failed, and the translation itself says it was held:
    in every case the survey plans it as to do, and a request the older release left in the state held is no state any more, so it is no record at all.
    Given the published English Stories "story-f", "story-g", "story-h" and "story-i"
    And "story-f" has a Spanish translation that is held, though its request says only that a run started
    And "story-g" has a Spanish translation that is held, though its request was written again and not yet run
    And "story-h" has a Spanish translation that is held, though its request says its run failed after saving it
    And "story-i" has a Spanish translation that is held, and its request is in the state held
    When the whole site is planned for "es-419"
    Then "story-f" is to do, because an older release held its translation
    And "story-g" is to do, because an older release held its translation
    And "story-h" is to do, because an older release held its translation
    And "story-i" is to do, because an older release held its translation

  Scenario: Every translation an older release held is run again and ends saved
    When the whole site is translated in this process for "es-419"
    Then "story-d" is run again
    And "story-d" is saved with its cost

  Scenario: A run that failed is remaining work, and one that is still going is not
    Given the Spanish request for "story-b" names this text and its run failed
    And the Spanish request for "story-c" names this text and its run is queued on an automation
    When the whole site is surveyed for "es-419"
    Then "story-b" is to do, with the reason its last run gave
    And "story-c" is queued

  Scenario: Every remaining Story is run, failures are isolated and the rows are printed
    Given the translation of "story-c" fails in the model service
    When the whole site is translated in this process for "es-419"
    Then "story-b" is saved with its cost
    And "story-c" is failed, saying the model service could not be reached
    And "story-a" is not run
    And "story-d", which an older release held, is run again and saved
    And the table has one row for each of the four Stories and a totals row

  Scenario: Running it again does only what remains
    Given the whole site was translated in this process for "es-419", and "story-c" failed
    When the whole site is translated in this process for "es-419" again
    Then only "story-c" is run

  Scenario: Saved translations are published, and a run that waits for budget publishes nothing
    Given the Spanish run of "story-b" saves and the Spanish run of "story-c" waits for budget
    When the whole site is translated in this process for "es-419" with --publish-clean
    Then the Spanish translation of "story-b" is published through the ordinary publish path
    And the Spanish translation of "story-c" is not published and its row says it waits for budget
    And the Spanish translation of "story-d", which an older release held, was translated again and is published through the ordinary publish path

  Scenario: A translation saved earlier and never published is published by --publish-clean
    When the whole site is translated in this process for "es-419" with --publish-clean
    Then the Spanish translation of "story-a" is published through the ordinary publish path

  Scenario: A translation of older text is never published: the Story is translated again and that is published
    Given "story-a" was published again after its translation was saved
    When the whole site is translated in this process for "es-419" with --publish-clean
    Then "story-a" is run again for its new text
    And the Spanish translation published for "story-a" is the one of its new text

  Scenario: A dry run predicts the cost and writes nothing
    Given the procedure has measured Spanish runs
    When the whole site is planned for "es-419"
    Then the plan lists "story-b", "story-c" and "story-d" with a predicted cost each
    And no request, translation or publish was written

  Scenario: A language with no measured run has no prediction, and says so
    When the whole site is planned for "es-419"
    Then the rows to do say that no run of the language has been measured

  Scenario: With an automation the work is queued for the site's runner
    When the whole site is queued on the automation "mom.story-localize" for "es-419" with --publish-clean
    Then the Spanish requests of "story-b", "story-c" and "story-d" are wanted, name that automation and ask for a clean result to be published
    And no procedure was run here

  Scenario: A flag that takes a value is refused when it is given none, before anything is written
    `--automation` with no ID once parsed as a switch and queued every request on the automation "True", which nothing ever starts. The parser refuses a flag of
    the command that takes a value when none follows, and says what it expects.
    When an operator signed in with AWS credentials runs "papyrus stories localize --all --language es-419 --automation"
    Then it is refused because --automation needs a value: an automation ID
    And no request was written by the command
    When an operator signed in with AWS credentials runs "papyrus stories localize --story story-b --language es-419 --automation"
    Then it is refused because --automation needs a value: an automation ID
    And no request was written by the command
    When an operator signed in with AWS credentials runs "papyrus stories localize --all --language --automation mom.story-localize"
    Then it is refused because --language needs a value: a language tag

  Scenario: A request queued on another automation than the one named is queued again
    A request an earlier call left queued on an automation that is not the one named now (for example "True") is started by nothing of this call's, so it is
    remaining work and is written again with the right automation.
    Given the Spanish request for "story-b" is queued on the automation "True"
    When the whole site is queued on the automation "mom.story-localize" for "es-419" with --publish-clean
    Then the Spanish request of "story-b" is wanted on the automation "mom.story-localize"

  Scenario: A Story whose lineage id contains the separator is surveyed and planned like any other
    The ids the site gives a Story with a long headline end in a hash after a double hyphen. Such a Story is a primary Story: its translation is
    the same id with the language after one more double hyphen, and neither the survey nor the plan treats it as anything else.
    Given the published English Story "content-item-a-florida-deputy-used-police-databases-and-plate-readers-to--bde88a5abce21df8" at its first text
    And the procedure has measured Spanish runs
    When the whole site is planned for "es-419"
    Then "content-item-a-florida-deputy-used-police-databases-and-plate-readers-to--bde88a5abce21df8" is to do because nothing was ever requested
    And "content-item-a-florida-deputy-used-police-databases-and-plate-readers-to--bde88a5abce21df8" has a predicted cost and no reason it cannot be planned

  Scenario: Every enabled language is covered by --all-languages
    Given the site also writes in "zh-Hans"
    When the whole site is surveyed for every enabled language
    Then "story-b" is to do in "es-419" and in "zh-Hans"

  Scenario: The command prints a row for each Story and fails saying to run it again when one failed
    Given the translation of "story-c" fails in the model service
    When an operator signed in with AWS credentials runs "papyrus stories localize --all --language es-419"
    Then the output has a "saved" row for "story-b" and a "failed" row for "story-c" and a totals row
    And the command fails saying 1 of 4 translations failed and that running it again does only what remains

  Scenario: The command refuses a call it cannot do before it writes anything
    When an operator signed in with AWS credentials runs "papyrus stories localize --all --story story-b --language es-419"
    Then it is refused saying --all translates every Story
    When an operator signed in with AWS credentials runs "papyrus stories localize --all"
    Then it is refused saying --all needs exactly one of --language and --all-languages
    When an operator signed in with AWS credentials runs "papyrus stories localize --all --language en"
    Then it is refused saying en is the primary language
    When a person signed in without AWS credentials runs "papyrus stories localize --all --language es-419"
    Then it is refused naming the operator lane and --automation
    And no request was written by the command

  Scenario: The command's dry run prints the predicted cost and writes nothing
    Given the procedure has measured Spanish runs
    When an operator signed in with AWS credentials runs "papyrus stories localize --all --language es-419 --dry-run"
    Then the output ends with a plan line for 3 Stories to do
    And no request was written by the command

  Scenario: A plan reads what depends only on the section and the language once, and the request budget allows for the work
    A plan reads each Story's own text and translation, but the settings, the editing packs, the glossary and the register guidelines depend only on the site,
    the section and the language, so they are read once for the whole plan and shared by every Story. Each translation still to do is a unit of work in the
    command's request budget (200 plus 8 for each), so a plan of hundreds of Stories is not reported as a runaway loop.
    Given the procedure has measured Spanish runs
    When an operator signed in with AWS credentials runs "papyrus stories localize --all --language es-419 --dry-run"
    Then every Story of the plan was planned with the same shared reads
    And the request budget of the command allows for the 3 translations to do

  Scenario: Only the Stories whose text was updated in the range are surveyed
    A Story's text was updated when its current published version was published: the published summary's versionPublishedAt, which the survey already
    reads, so the range costs no further read. The start of the range is included and the end is not, and a date with no time is midnight UTC.
    Given "story-a" was last published at "2026-11-01T12:00:00Z"
    And "story-b" was last published at "2026-11-10T00:00:00Z"
    And "story-c" was last published at "2026-11-15T23:59:59Z"
    And "story-d" was last published at "2026-11-16T00:00:00Z"
    When the Stories updated since "2026-11-10" and before "2026-11-16" are surveyed for "es-419"
    Then "story-b" is to do because nothing was ever requested
    And "story-c" is to do because its request is for older text
    And "story-a" is not listed
    And "story-d" is not listed
    And the survey read the published summaries once and the requests through their state index, never a table per Story

  Scenario: A Story first published long ago and published again in the range is in the range
    The first publication date never moves, so it says when a Story appeared and not when its text last changed. The range reads the date of the current version.
    Given "story-b" was first published at "2026-01-05T09:00:00Z" and last published at "2026-11-12T09:00:00Z"
    When the Stories updated since "2026-11-10" are surveyed for "es-419"
    Then "story-b" is to do because nothing was ever requested

  Scenario: A range with only a start or only an end is open on the other side
    Given "story-a" was last published at "2026-11-01T12:00:00Z"
    And "story-b" was last published at "2026-11-12T12:00:00Z"
    When the Stories updated before "2026-11-05" are surveyed for "es-419"
    Then "story-a" is up to date
    And "story-b" is not listed

  Scenario: A Story with no publish time cannot be dated and is left out, and the range says so
    Given "story-b" was last published at "2026-11-12T12:00:00Z"
    When the Stories updated since "2026-11-10" are surveyed for "es-419"
    Then "story-b" is to do because nothing was ever requested
    And "story-a" is not listed
    And the range reports 3 Stories left out for having no publish time

  Scenario: A duration counts back from now, in days, hours or weeks
    When the range "7d" is read as the start at "2026-11-17T08:30:00Z"
    Then the range starts at "2026-11-10T08:30:00Z"
    When the range "36h" is read as the start at "2026-11-17T08:30:00Z"
    Then the range starts at "2026-11-15T20:30:00Z"
    When the range "1w" is read as the start at "2026-11-17T08:30:00Z"
    Then the range starts at "2026-11-10T08:30:00Z"
    When the range "2026-11-10T06:00:00+02:00" is read as the start at "2026-11-17T08:30:00Z"
    Then the range starts at "2026-11-10T04:00:00Z"

  Scenario: A range that is malformed or backwards is refused before anything is read or written
    When an operator signed in with AWS credentials runs "papyrus stories localize --all --language es-419 --updated-since last-week"
    Then it is refused saying --updated-since must be an ISO date or a duration
    When an operator signed in with AWS credentials runs "papyrus stories localize --all --language es-419 --updated-before 0d"
    Then it is refused saying --updated-before must be longer than zero
    When an operator signed in with AWS credentials runs "papyrus stories localize --all --language es-419 --updated-since 2026-11-16 --updated-before 2026-11-10"
    Then it is refused saying --updated-since must be earlier than --updated-before
    When an operator signed in with AWS credentials runs "papyrus stories localize --story story-b --language es-419 --updated-since 2026-11-10"
    Then it is refused saying the range narrows --all
    And no request was written by the command

  Scenario: A range that holds no Story says so and does nothing
    Given "story-a" was last published at "2026-11-01T12:00:00Z"
    When an operator signed in with AWS credentials runs "papyrus stories localize --all --language es-419 --updated-since 2026-12-01 --publish-clean"
    Then the output says no published Story was updated since 2026-12-01 and there is nothing to translate
    And no request was written by the command
    And no procedure was run here

  Scenario: A dry run with a range predicts only the Stories in it
    Given "story-b" was last published at "2026-11-12T12:00:00Z"
    And "story-c" was last published at "2026-11-01T12:00:00Z"
    And the procedure has measured Spanish runs
    When an operator signed in with AWS credentials runs "papyrus stories localize --all --language es-419 --updated-since 2026-11-10 --dry-run"
    Then the output ends with a plan line for 1 Stories to do
    And the output lists "story-b" and not "story-c"
    And no request was written by the command

  Scenario: Running with a range translates only the Stories in it
    Given "story-b" was last published at "2026-11-12T12:00:00Z"
    And "story-c" was last published at "2026-11-01T12:00:00Z"
    When the Stories updated since "2026-11-10" are translated in this process for "es-419"
    Then only "story-b" is run

  Scenario: Queueing with a range queues only the Stories in it
    Given "story-b" was last published at "2026-11-12T12:00:00Z"
    And "story-c" was last published at "2026-11-01T12:00:00Z"
    When the Stories updated since "2026-11-10" are queued on the automation "mom.story-localize" for "es-419" with --publish-clean
    Then the Spanish request of "story-b" is wanted and names that automation
    And "story-c" has no new Spanish request

  Scenario: --publish-clean with a range publishes a saved translation only when its Story is in the range
    "story-a" has a translation saved earlier and never published. Without a range --publish-clean would publish it; with a range that leaves its Story out
    it is not even surveyed, so it stays unpublished until a person or a later run without that range publishes it.
    Given "story-a" was last published at "2026-11-01T12:00:00Z"
    And "story-b" was last published at "2026-11-12T12:00:00Z"
    When the Stories updated since "2026-11-10" are translated in this process for "es-419" with --publish-clean
    Then the Spanish translation of "story-b" is published through the ordinary publish path
    And the Spanish translation of "story-a" is not published

  Scenario: --publish-clean with a range publishes a saved translation of a Story that is in the range
    Given "story-a" was last published at "2026-11-12T12:00:00Z"
    When the Stories updated since "2026-11-10" are translated in this process for "es-419" with --publish-clean
    Then the Spanish translation of "story-a" is published through the ordinary publish path
