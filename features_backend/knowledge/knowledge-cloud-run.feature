Feature: The scheduled cloud knowledge run
  Once a week an unattended pipeline in AWS runs the same steps an operator runs by
  hand: it exports the published items into a Biblicus corpus, models the topics with
  stable cluster identity, extracts typed entities, imports the run, lets an AI
  reviewer (GPT-6 Luna) review what the extractor proposed, writes the knowledge
  snapshot and its weekly archive, syncs the wiki and, last, projects the site.
  Each stage is one container task. It reads its inputs from the publication's state
  in S3, writes what it changed back, and records itself in a DynamoDB ledger keyed by
  publication and ISO week. Every stage can run again safely. A failure stops the
  state machine before projection, so the site stays as it was.

  Background:
    Given the cloud run for the publication "shipped" in execution "manual-1" started on 2026-10-26

  Scenario: The stages follow the runbook and projection is last
    Then the stages are, in order: corpus-sync, topic-model, typed-extraction, publish-run, ai-review, publish-relations, snapshot, archive, wiki-sync, projection

  Scenario: The corpus stage exports, indexes and extracts, and keeps the corpus in S3
    When the stage "corpus-sync" runs
    Then the stage succeeded
    And the commands include "papyrus knowledge corpus export"
    And the commands include "biblicus reindex"
    And the state in S3 holds "corpus/raw/papyrus/item-1.md"

  Scenario: Topic identity is matched against the previous run carried in S3
    Given the previous run id "prev123" is in the state
    When the stages "corpus-sync", "topic-model" run
    Then the identity command was given "--previous prev123"

  Scenario: The first run has no previous run
    When the stages "corpus-sync", "topic-model" run
    Then the identity command was not given "--previous"

  Scenario: The run is recorded for next week only after the import was applied
    Given the stages "corpus-sync", "topic-model", "typed-extraction" have run
    When the stage "publish-run" runs and the apply command fails
    Then the stage failed
    And the state in S3 has no "corpus/knowledge-run.json"
    When the stage "publish-run" runs
    Then the state in S3 records the current topic run as the previous run

  Scenario: The archive stage is called with the snapshot's options and never replaces a week
    When the stages "snapshot", "archive" run
    Then the archive command has the snapshot's options and the Monday of the week "2026-10-26"
    And no command was given "--replace"

  Scenario: A week that is already archived keeps its entry and says so in the ledger
    Given the site already holds the archive entry of the week from run "run9da9"
    When the stage "archive" runs
    Then the stage succeeded
    And no command was given "knowledge snapshot archive"
    And the ledger details for "archive" say "kept-existing (run run9da9)"

  Scenario: A corrupt archive entry fails the stage instead of being skipped or replaced
    Given the site holds a corrupt archive entry for the week
    When the stage "archive" runs
    Then the stage failed
    And no command was given "knowledge snapshot archive"
    And no command was given "--replace"

  Scenario: An archive entry for another week fails the stage
    Given the site holds an archive entry for the week that says it is for 2026-10-19
    When the stage "archive" runs
    Then the stage failed

  Scenario: A week without an entry is archived without replacing anything
    When the stage "archive" runs
    Then the stage succeeded
    And the commands include "knowledge snapshot archive"
    And no command was given "--replace"

  Scenario: Wiki pages are published without projecting
    When the stage "wiki-sync" runs
    Then the wiki publish command was given "--no-trigger"

  Scenario: Projection keeps the deletion guard on
    When the stage "projection" runs
    Then the stage succeeded
    And no command was given "--allow-deletions"

  Scenario: The site code is the commit the live site runs
    When the stage "snapshot" runs
    Then the site was fetched at the deployed commit of the Amplify app

  Scenario: The deployed commit is that of the successful deploy that ended last
    Given the Amplify jobs "60" succeeded with commit "slow" at minute 10 and "61" succeeded with commit "fast" at minute 20
    Then the deployed commit is "fast" in either order of listing

  Scenario: A checkout that is not the deployed commit stops the stage
    Given the checkout comes out at a different commit
    When the stage "snapshot" runs
    Then the stage failed
    And no command was given "knowledge snapshot"

  Scenario: Projection runs the Papyrus release the site pins
    When the stage "projection" runs
    Then the pinned release from requirements-publication.txt was installed before the project command
    And the project command ran with the pinned release first on the Python path

  Scenario: A site without requirements-publication.txt projects with the Papyrus version of its site.json
    Given the site has no requirements-publication.txt and its infra/site.json says papyrusVersion "5.42.1"
    When the stage "projection" runs
    Then the stage succeeded
    And the pinned release "papyrus-newsroom==5.42.1" was installed before the project command

  Scenario: A site with neither file projects with the release the image carries
    Given the site has no requirements-publication.txt and no infra/site.json
    And the image carries Papyrus "5.50.0"
    When the stage "projection" runs
    Then the stage succeeded
    And the pinned release "papyrus-newsroom==5.50.0" was installed before the project command

  Scenario: A pin without the projection lease stops the projection before it writes
    Given the pinned release lacks the projection lease
    When the stage "projection" runs
    Then the stage failed
    And no command was given "system pages project"

  Scenario: Every stage is recorded in the ledger by publication, week and execution
    When the stage "snapshot" runs
    Then the ledger says "snapshot" succeeded for "shipped" in "2026-W44"

  Scenario: A stage that already succeeded in this execution is not run again
    Given the stage "snapshot" has run
    When the stage "snapshot" runs
    Then the commands were not repeated

  Scenario: A different execution of the same week runs the stage again
    Given the stage "snapshot" has run
    When the stage "snapshot" runs in execution "scheduled-2"
    Then the stage succeeded
    And the commands include "knowledge snapshot"

  Scenario: A failed command fails the stage and the ledger keeps the reason
    Given the command "knowledge snapshot archive" fails
    When the stage "archive" runs
    Then the stage failed
    And the ledger says "archive" failed for "shipped" in "2026-W44"

  Scenario: A test execution can inject a failure into a stage
    Given the execution is "test-fail-1" and asks for a failure in "snapshot"
    When the stage "snapshot" runs
    Then the stage failed
    And no command was given "knowledge snapshot"

  Scenario: A scheduled execution ignores an injected failure
    Given the execution is "weekly-1" and asks for a failure in "snapshot"
    When the stage "snapshot" runs
    Then the stage succeeded

  Scenario: The AI reviewer accepts an entity only on evidence quoted from the item text
    Given the extractor proposed the entities "VoxCPM2" and "27B"
    And the AI reviewer accepts "VoxCPM2" quoting "OpenBMB released VoxCPM2, a 2B-parameter text-to-speech model"
    And the AI reviewer rejects "27B" as a size
    When the stage "ai-review" runs
    Then "VoxCPM2" was accepted by "ai"
    And "27B" was rejected by "ai"
    And the review log records the decisions

  Scenario: An accept with an invented quote changes nothing
    Given the extractor proposed the entities "VoxCPM2"
    And the AI reviewer accepts "VoxCPM2" quoting "VoxCPM2 is a famous model"
    When the stage "ai-review" runs
    Then nothing was accepted or rejected

  Scenario: The OpenAI key comes from an SSM SecureString parameter
    Given the extractor proposed the entities "VoxCPM2"
    When the stage "ai-review" runs
    Then the key was read from the SSM parameter "/papyrus/shipped/openai-api-key"

  Scenario: A relation is accepted only when the quote names both entities, member_of included
    Given the accepted entities "VoxCPM2" and "MiniCPM-4" and the proposed relation "member_of" between them
    And the AI reviewer accepts the relation quoting "built on the MiniCPM-4 backbone"
    When the AI reviews the relations
    Then the relation stays proposed
    Given the AI reviewer accepts the relation quoting "OpenBMB released VoxCPM2, a 2B-parameter text-to-speech model built on the MiniCPM-4 backbone"
    When the AI reviews the relations
    Then the relation is accepted by "ai"

  Scenario: A new cluster is named only when member titles are quoted
    Given a new cluster whose members are "Qwen3-TTS", "Kokoro TTS", "Chatterbox", "Voxtral TTS"
    And the AI reviewer names it "Open text-to-speech models" quoting the first three titles
    When the AI reviews the clusters
    Then the cluster is accepted as "Open text-to-speech models"

  Scenario: Projection stages use the site's plugins and refuse a different list
    Given the deployed site enables the plugins "reader-steering" only
    When the stage "projection" runs
    Then the stage failed
    And no command was given "system pages project"
    And the ledger error names "newsletter"

  Scenario: Every site-writing stage checks the plugins first
    Given the deployed site enables no plugins
    Then the stages "snapshot", "archive", "projection" each fail before running any command

  Scenario: The run only writes: it never reconciles, replaces an archived week or deletes
    When the stages "snapshot", "archive", "wiki-sync", "projection" run
    Then no command was given "--reconcile"
    And no command was given "--allow-deletions"
    And no command was given "--replace"
    And the project command passes the plugins "newsletter,reader-steering"

  Scenario: A site that sets no monitor source exports and counts its own items only
    When the stages "corpus-sync", "topic-model", "typed-extraction", "publish-run", "snapshot" run
    Then no command was given "--monitor"

  Scenario: A site that sets monitorSources exports the monitor records as data, dated for the week
    Given the site sets the monitor sources "huggingface" for 26 weeks
    When the stage "corpus-sync" runs
    Then the stage succeeded
    And the commands include "--monitor-sources huggingface --monitor-weeks 26"
    And the commands include "--as-of 2026-10-26"
    And the state in S3 holds "runs/2026-W44/monitor-records.json"

  Scenario: A site that sets no monitor weeks exports all history
    Given the site sets the monitor sources "huggingface" for all history
    When the stage "corpus-sync" runs
    Then the stage succeeded
    And the commands include "--monitor-sources huggingface"
    And no command was given "--monitor-weeks"

  Scenario: A site can ask for the stories its monitors routed to it as monitor records
    Given the site sets the monitor sources "routed" for 26 weeks
    When the stage "corpus-sync" runs
    Then the stage succeeded
    And the commands include "--monitor-sources routed --monitor-weeks 26"

  Scenario: A site names the item types that are its documents
    Given the site names the corpus types "article, page, release"
    When the stage "corpus-sync" runs
    Then the stage succeeded
    And the commands include "--types article,page,release"

  Scenario: A site that names no corpus types and lists none has article and page as its documents
    When the stage "corpus-sync" runs
    Then the commands include "--types article,page"

  Scenario: A site's documents are the types its projection lists, without the wiki pages and newsletter issues the run makes
    Given the site lists the item types "release, article, post, newsletter_issue, wiki_page" in its projection
    When the stage "corpus-sync" runs
    Then the commands include "--types article,page,release,post"

  Scenario: Every command that reads the site's items is given the same document types
    Given the site names the corpus types "article"
    And the stages "corpus-sync", "topic-model", "typed-extraction" have run
    When the stages "publish-run", "snapshot", "archive", "wiki-sync" run
    Then each of the commands "knowledge runs publish", "knowledge snapshot", "knowledge snapshot archive", "knowledge wiki sync" was given "--types article"

  Scenario: A corpus too small for the topic model fails the stage with the reason
    Given the corpus has 4 documents
    When the stage "topic-model" runs
    Then the stage failed
    And the failure says "needs at least 7"

  Scenario: A site that sets no Reference documents bucket exports its own items only
    When the stages "corpus-sync", "topic-model", "typed-extraction", "publish-run", "snapshot" run
    Then no command was given "--reference-documents"

  Scenario: A site that sets a Reference documents bucket exports the texts of its References as documents
    Given the site sets the Reference documents bucket "media-bucket" with the extractor "markitdown"
    When the stage "corpus-sync" runs
    Then the stage succeeded
    And the commands include "--reference-documents-bucket media-bucket --reference-documents-extractor markitdown"
    And the commands include "--corpus-key shipped"
    And the state in S3 holds "runs/2026-W44/reference-documents.json"

  Scenario: A site that asks for its accepted References as documents needs no bucket
    Given the site asks for its accepted References as the Reference documents
    When the stage "corpus-sync" runs
    Then the stage succeeded
    And the commands include "--reference-documents-accepted --reference-documents-out"
    And the commands include "--corpus-key shipped"
    And no command was given "--reference-documents-bucket"

  Scenario: A site that asks for its accepted References has them read by the import, the snapshot, the archive and the wiki
    Given the site asks for its accepted References as the Reference documents
    And the stages "corpus-sync", "topic-model", "typed-extraction" have run
    When the stages "publish-run", "snapshot", "archive", "wiki-sync" run
    Then each of the commands "knowledge runs publish", "knowledge snapshot", "knowledge snapshot archive", "knowledge wiki sync" was given "--reference-documents" with the week's Reference documents file

  Scenario: The import, the snapshot, the archive and the wiki read the same Reference documents file
    Given the site sets the Reference documents bucket "media-bucket" with the extractor "markitdown"
    And the stages "corpus-sync", "topic-model", "typed-extraction" have run
    When the stages "publish-run", "snapshot", "archive", "wiki-sync" run
    Then each of the commands "knowledge runs publish", "knowledge snapshot", "knowledge snapshot archive", "knowledge wiki sync" was given "--reference-documents" with the week's Reference documents file

  Scenario: Reference documents and monitor records are separate sources
    Given the site sets the monitor sources "routed" for 26 weeks and the Reference documents bucket "media-bucket"
    When the stage "corpus-sync" runs
    Then the stage succeeded
    And the commands include "--monitor-records-out"
    And the commands include "--reference-documents-out"

  Scenario: The import, the snapshot, the archive and the wiki read the same records file
    Given the site sets the monitor sources "huggingface" for 26 weeks
    And the stages "corpus-sync", "topic-model", "typed-extraction" have run
    When the stages "publish-run", "snapshot", "archive", "wiki-sync" run
    Then each of the commands "knowledge runs publish", "knowledge snapshot", "knowledge snapshot archive", "knowledge wiki sync" was given "--monitor-records" with the week's records file

  Scenario: Only the import is given the ledger of what it wrote before, kept with the corpus so it outlives the week
    Given the site sets the monitor sources "huggingface" for 26 weeks
    And the stages "corpus-sync", "topic-model" have run
    When the stages "typed-extraction", "publish-run", "snapshot" run
    Then the command "knowledge runs publish" was given "--monitor-ledger" with the corpus's import ledger
    And no command "knowledge snapshot" was given "--monitor-ledger"

  Scenario: A publication that belongs to a tenant runs every papyrus command under that tenant
    The run writes the wiki and the knowledge records of a tenant's publication. A command with no tenant would
    write rows the tenant's readers never see, so the tenant the site names is part of every command's environment.
    Given the site sets the tenant "machines-on-machines"
    When the stages "wiki-sync", "projection" run
    Then every papyrus command ran with the tenant "machines-on-machines"
