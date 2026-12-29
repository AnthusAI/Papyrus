# Announcements: saying a Story once on each channel

An Announcement is the publication's decision to say something about one or more Stories. Each channel's version of that decision is a Delivery: the words, the approval it runs under, its edit window and its record of attempts. Site owners set the rules, the budget and the review policy; editors and agents draft, edit, schedule, correct and withdraw; the workers send each Delivery once. Email lists and newsletters use the same two records.

Documentation: [Announcement and Delivery records](../../docs/announcement-records.md), [Announcements (X)](../../docs/announcements.md), [Setting up X announcements for your publication](../../docs/x-announcements-setup.md), [Announcements learn from a person's edits](../../docs/announcement-learning.md), [Scheduled publishing](../../docs/scheduled-publishing.md)
Guide: `papyrus guide announcements`

## An Announcement is a decision, a Delivery is a channel's version

The two records, how they are linked, and the guarantees that hold for every channel.

- [An Announcement is decided once](announcement-decided-once.feature)
- [X is a channel of an Announcement, not a model of its own](announcements-x-model.feature)
- [The announces and supersedes relation types](announcement-relation-types.feature)
- [One live Delivery for each Announcement, channel and account](delivery-one-live-per-channel.feature)
- [Delivery text lives in S3, not in the catalog](delivery-no-text-in-the-catalog.feature)
- [Every wait is a named time on the Delivery](delivery-due-time.feature)
- [A Story shows where it was announced](announcement-story-shows-where-announced.feature)
- [One worker for each channel account](delivery-one-consumer-per-account.feature)

## The owner decides what is announced

Settings, the rule list, the floors no setting can lower, and the agent that starts an Announcement.

- [The site owner decides what is announced](announcement-settings.feature)
- [A site announces by a list of rules, each with its own bar](announcement-rule-list.feature)
- [People at a terminal add, change and remove rules](announcement-rules-cli.feature)
- [X's own rules decide whether it gets a Delivery](announcements-x-rules.feature)
- [The three-star floor and the no-machine-five rule hold under every policy](announcement-review-floors.feature)
- [A publication can require its cover on the X post](native-cover-announcement.feature)
- [A publication announces its Stories on its LinkedIn page](linkedin-announcements.feature)
- [A person requires native covers at a terminal, checked against what the backend reports](native-cover-settings-cli.feature)
- [The announce agent listens for the changes that start an Announcement](announce-agent-definition.feature)
- [A page going live and a rating change reach the announce agent durably](announce-durable-triggers.feature)
- ["Why was this Story not announced?" has an answer](announcement-explain.feature)
- [A Story that missed X because of our own code is looked at again once the code is fixed](x-announcement-recovery.feature)

## Review, approval and release

How much a person sees before anything goes out, and who may do what.

- [Human review of announcements is a setting of each publication](announcement-review-policy.feature)
- [What an agent may do is one table, answered by one gate](announcement-review-permissions.feature)
- [A Delivery carries its own approval](delivery-approval-on-the-delivery.feature)
- [An Announcement is released on time and each Delivery waits for its approval](announcement-approval-and-release.feature)
- [Nothing is sent that no person had the chance to look at](delivery-nothing-unseen-is-sent.feature)
- [A Delivery under soft review posts by itself at its scheduled time](delivery-scheduled-send.feature)

## Drafting the words

How the machine words a post and what it checks before a person sees it.

- [X post words say only what the Story says](announcements-x-drafting.feature)
- [An X post carries only hashtags with real activity](announcement-hashtags.feature)
- [A draft does not repeat what the account already said](announcements-x-no-repeat.feature)
- [A Delivery blocked on its link check is rechecked when the site address changes](announcement-link-recheck.feature)
- [An X post links to the address the site's URL settings give the Story, never a guessed one](announcement-link-address.feature)
- [A newsletter roundup links each Story to the address the site's URL settings give it, never a guessed one](roundup-link-address.feature)
- [Manual mode: Papyrus drafts, a person posts and records the address](delivery-manual-mode.feature)

## Editing a Delivery before it goes

The edit window, versions, locks and how a person's changes are kept.

- [The announce agent gives each Delivery its release and lock times](announce-edit-windows.feature)
- [A Delivery is a draft with an edit window, and every edit is a new version](delivery-edit-window.feature)
- [A Delivery locks for the send job, and a late edit needs an unlock](delivery-lock-and-unlock.feature)
- [Editing is one set of operations for the newsroom, the CLI and agents](delivery-edit-operations.feature)
- [The draft editor reads versions and previews through the announcements doors](delivery-editor-door.feature)
- [A draft is previewed the way its channel will show it](delivery-channel-preview.feature)
- [A Delivery may hold candidate texts or pictures, one chosen](delivery-candidate-versions.feature)
- [What a person changed is pinned and a redraft never overwrites it](delivery-pinned-human-edits.feature)
- [What a person changed is recorded, with how far it should reach](delivery-edit-capture.feature)
- [A preferred version teaches without sending again](delivery-preferred-version.feature)

## X threads

A thread is a person's work, written with the article and sent as one illustrated set of posts.

- [A thread written with the article is announced as an illustrated thread](announcement-article-threads.feature)
- [The thread is written with the article, and a Story is never announced twice](announcement-story-thread.feature)
- [A thread is a list of posts a person or agent reads, edits, previews and schedules](announcement-thread-posts.feature)
- [An agent drafts and schedules a thread from the command line](announcement-agent-thread-cli.feature)

## Sending through Caducus

Budgets, spacing, the account connection and the attempt log that make a send happen once.

- [A site owner connects the X account](x-account-connection.feature)
- [An announcement is posted through Caducus's x channel, once](announcements-x-through-caducus.feature)
- [A dry run sends nothing; a real Delivery is sent once by the account worker](announcements-x-dry-run-and-sending.feature)
- [Announcements never cost more than the owner allowed](announcements-x-budget-and-pause.feature)
- [Post spacing on one account](announcement-post-spacing.feature)
- [An attempt is handed to Caducus under its attempt event id](attempt-event-id.feature)
- [A retry is an attempt](delivery-a-retry-is-an-attempt.feature)
- [An attempt is written before the call](delivery-attempt-written-before-the-call.feature)
- [An attempt opens only on a Delivery that may be sent](delivery-attempt-opening-guard.feature)

## Corrections and withdrawals

Fixing a post that went out, and taking back what can be taken back.

- [A correction at the command line is checked and written as the next generation](announcements-correct-cli.feature)
- [A signed-in editor's correction goes through the write door](announcements-correct-signed-in.feature)
- [A correction on X deletes the old post and records the cost](announcements-correction-deletes-old-post.feature)
- [A correction is made only for a Delivery that went out](delivery-corrections-hardening.feature)
- [Whenever the announce agent wakes for an Announcement, a correction a crash left half done is finished and what cannot be finished is on Today](delivery-invariants.feature)
- [Withdrawing takes a Delivery back where it can be, and says who did](announcements-withdraw.feature)
- [A signed-in editor's Delivery writes go through the write door](announcements-withdraw-signed-in.feature)
- [A signed-in editor records a hand-made post through the write door](announcements-record-manual-signed-in.feature)
- [Retiring a Story takes back what was announced about it](announcement-retire-withdraws.feature)

## Five walkthroughs, from the timer to the line on Today

Read one of these first: each follows one use case end to end over the same records, and only the list's settings differ.

- [The weekly Distinctive Mark email, an issue Story on the board all week](walkthrough-weekly-distinctive.feature)
- [The weekly Machines on Machines newsletter, which only goes when a person approves it](walkthrough-weekly-mom.feature)
- [The daily Machines on Machines summary, a day at a time](walkthrough-daily-mom.feature)
- [A message for every new item, sent when the item goes live](walkthrough-every-item.feature)
- [Announced right away, then massaged, and the next one is better for it](walkthrough-announce-then-massage.feature)

## Email lists, alerts and newsletters

The same records carry email: alerts, cadences, roundups and assembled issues.

- [A list carries its cadence, time, time zone and rule as data](list-cadence.feature)
- [A daily summary list sends one summary a day through the weekly assembly, lock and send](daily-summary.feature)
- [A person assembles a list's coming issue now, as a draft](lists-assemble.feature)
- [An issue of a roundup list is mailed as one issue, and can be looked at before it is sent](roundup-email.feature)
- [The site's lists are read and checked by anyone and changed by an editor or an admin, a person or an agent, from the command line and the hosted tools](list-settings-commands.feature)
- [An every-item list holds its messages through its quiet hours and sends them in order afterwards](quiet-hours.feature)
- [An email alert is the email Delivery of a Story's Announcement](email-alerts-on-the-new-records.feature)
- [An email Delivery holds counts that match Caducus's records](delivery-counts.feature)
- [A newsletter is assembled: slots fill as Stories qualify](newsletter-assembly.feature)
- [The newsletter assembler agent fills the coming issue on its wakes](newsletter-assembler-agent.feature)
- [A roundup issue is an Announcement and an email Delivery](roundup-issues-on-the-new-records.feature)
- [Sent roundup issues are converted once into Announcements and Deliveries](roundup-issue-conversion.feature)

## The Announcements list, command line and console

What owners, editors and agents see and call.

- [People and agents at a terminal manage announcements](announcements-cli.feature)
- [The command line and hosted tools explain announcements and threads](announcement-guides-and-help.feature)
- [A Story and the list show each Delivery in words and marks](announcement-list-lines.feature)
- [The list shows the effort on each Delivery](announcement-list-effort.feature)
- [Every mark the backend names is an icon the console draws](announcement-list-marks.feature)
- [Owners and agents see pace and blocked Stories, and can retry a failed post](announcement-operations.feature)

## Pods and X search

Announcement history kept in pods, and searching X with the publication's connection.

- [Announcement and Delivery notes in a pod](pod-announcement-delivery-notes.feature)
- [A pod's notes load as history and send nothing](pod-load-announcements.feature)
- [An editor can search X with the publication's existing connection](opportunities-connected.feature)
- [Retain a private inbox decision](opportunities-decisions.feature)
- [Find a Reference that adds something to an X discussion](opportunities-pilot.feature)
- [Saved X links are read only after verifying the Reference library](x-saved-reference-destination.feature)

## Migrations and build checks

- [The single announcement rule becomes a one-rule list](announcement-rules-migration.feature)
- [Every call the Announcements page makes reaches its operation](announcements-appsync-requests.feature)
- [The write door runs on what the image service function carries](announcements-write-door-bundle.feature)

## Not yet placed in the reading order

Added by scripts/generate_feature_chapters.py. Move each entry into the group it belongs to, and say in your own words what it specifies.

<!-- generated:chapter-features -->
- [One working document per list: an issue Story or the Delivery](list-working-document.feature)
- [Switching a weekly list to an issue Story is checked first, over the command line and the MCP tools](list-switch-check.feature)
- [A weekly issue that is a Story is read and steered through the operation table](issue-story-operations.feature)
- [An editor or an agent lists newsletter issues and mails a test copy to the signed-in account](newsletter-issue-commands.feature)
- [An approved issue is handed to the site once, and closed from what Caducus says happened](newsletter-send-path.feature)
- [The hosted tools write a person's Delivery decisions through the write door](announcements-write-door-hosted-tools.feature)
- [The announce agent also drafts a LinkedIn post, under LinkedIn's own mode](linkedin-announce-wake.feature)
- [LinkedIn posts go out only when the owner turned LinkedIn on, and never as a backlog](linkedin-sending.feature)
- [A post that went on X is withdrawn through the site's runner from the command line and the connector alike](announcement-withdraw-by-the-runner.feature)
- [Every announcement's words pass the site's copy edit before anything is sent](announcement-copy-edit-gate.feature)
<!-- /generated:chapter-features -->
