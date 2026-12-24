# Announcements: how Stories are announced on X

A site announces its Stories on the publication's own X account: one Announcement for each Story, one Delivery for each channel (X today), decided once and never repeated. Most of it is automatic; a person decides the rules, the review, the budget and the time. This guide is the whole picture; `papyrus announcements --help` lists every command, and `papyrus guide announcement-commands` is the full command reference.

## How a Story is chosen

The announce agent wakes when a Story's page goes live or its rating changes, and asks the site's rules. A Story is announced when it is published, not retired, and any one rule matches. A rule names Story types (`article`, `post`), optional sections (none means every section), and a bar of 3, 4 or 5 stars. Floors sit under every rule and are not settings: nothing under three stars is announced, and a five counts only when a person gave it. References are never announced. A rule announces only what became announceable after the rule took effect, so a new rule announces no backlog. No setting checks a Story's sources: the Story checklist (fact check, reference review, the publish rule) is the one place that does, and a published Story has passed it.

```
papyrus announcements settings show
papyrus announcements explain --story slow-water
papyrus announcements blocked list
```

`explain` names the rule that matched, or why none did. `blocked list` lists the Stories that qualified and are waiting, each with its reason (paused, budget reached, a failed check, an account to reconnect). A failed check names itself and its problem: `Blocked: check failed: length: Too long for X by 45 characters`.

A hand-written X thread replaces all of this for one Story: see `papyrus guide x-threads`. A Story has one X announcement, so a thread and an automatic post never both go out.

## Modes

The mode is `off` (the default, nothing is made), `dry_run` (the exact post is built and checked and shown as "Dry run: not sent", with no cost and no send) or `on`. An admin turns announcements on, a person or an agent in the admin's session.

## The post

The words are drafted from the Story's title, dek and summary under the site's writing guidelines and its `announcement` rules, then checked: length as X counts it (a link weighs 23), no invented mention or link, and a fact check against the Story. A draft that fails a check is not sent: its Delivery reads "Blocked: check failed", one review request is raised, and it is drafted again only when the Story or the guidelines change. Up to two hashtags are added, chosen by their real activity on X: only a candidate with at least 50 posts in the last seven days is used, and none when none clears it. Each count is one paid read at the site's `countRecent` price.

```
papyrus announcements preview slow-water
papyrus announcements hashtags list slow-water
papyrus announcements stories list slow-water
```

`preview` builds the post a Story would get and sends nothing (it makes one model call). The site's own function builds it, with the site's public address, URL settings and model key, so it answers the same from the command line and from the hosted tools; a Story whose page has no address under the site's URL settings says so and builds no post. `stories list` shows where a Story was announced, one line for each Delivery.

## Finding places to reply (Opportunities search)

An admin opts the site in to paid X search in the newsroom (Administration, Announcements, Opportunities search): a separate allowance, the billing cycle day and X's read prices. A signed-in editor or admin, or an agent working in that session, can then run one bounded search for any query, the same as the newsroom console, with no other grant:

```
papyrus announcements opportunities search --query "independent audit -is:retweet"
```

`--reference ID` optionally seeds the search from an accepted Reference rated 4 or 5 stars; it is never required.

It lists the public posts with their exact links, their context (the conversation, the time and the links in the post) and a receipt, and keeps the receipt in the search history. It reserves the worst case from the allowance before X is asked, makes one GET, never retries and never posts. Each request carries a request id (made for you, or `--request-id`): the site admits an id once, so a repeat is refused with the first run's id before anything is reserved. To search again, run the command again. The command is refused for a reader, another site's editor, a `--reference` that is not accepted and rated 4 or 5 stars, and when the allowance is used.

## Review and approval

How much human review a Delivery gets is one setting of the publication, with overrides for a channel, a kind of Announcement or a list; the narrowest wins. `hard`: a person must release it. `soft`: it goes at its lock time unless a person edits or stops it. `none`: fully automatic. The choice is written onto each Delivery when it is made and applies to Announcements made afterwards. A person can change one Delivery that has not gone.

```
papyrus announcements review show --channel x
papyrus announcements set-review --approval soft --channel x --reason "Review every post for now"
papyrus announcements set-delivery-review delivery-9 --approval hard
```

While a Delivery is a draft, anyone may read and edit its words: `versions list`, `deliveries preview`, `save-revision` (name the version you read with `--replaces`), `save-revision --candidate` to keep an alternative beside it, `candidates select`. A block a person pinned is changed only by a person (`pins update`). The edit windows in the settings (`editWindows`) say how long a draft stays open and how long before its release it locks; after the lock a save is refused until a person runs `unlock`. A person can teach later drafts from an edit with `examples create` and `set-preferred-version`.

## Scheduling and spacing

Each Delivery has a release time. A person, or an agent acting for them, moves it with `schedule` (an ISO time with its offset, or a local time with `--zone`); the lock keeps its distance from the release. A past time is refused.

```
papyrus announcements scheduled list --limit 10
papyrus announcements schedule delivery-9 --at "2026-12-14 09:00" --zone America/New_York
papyrus announcements history list --limit 10
papyrus announcements history list --limit 5 --text
```

Each Announcement in `history list` and `stories list` has its stored `state` (planned, released, cancelled, withdrawn) and an honest `status`: `blocked`, with the reason, when every live Delivery is blocked, so an Announcement a blocked draft holds back no longer reads `planned` for days.

Post spacing is the minimum number of minutes between posts on one account, set in the settings as `spacing`, keyed by `x#<account id>`. A post that would come too soon stays ready, says "post spacing" and is held back to a later time. `schedule` still makes the move and names every other post of the account that is nearer than the spacing.

## Budget, prices and pausing

The owner sets a budget for each X billing cycle (there is no default) and copies X's price list, with its date, into the settings. Announcements pause by themselves before the budget would be passed, and a budget pause ends by itself when there is room (a new cycle or a bigger budget). A pause a person made never ends by itself.

```
papyrus announcements budget show
papyrus announcements set-budget --amount 10.00 --billing-cycle-day 1
papyrus announcements pause --reason "Wrong figures in the digest"
papyrus announcements resume --reason "Fixed"
```

The prices are part of the settings document (see below). `budget show` shows the mode, the pause, the spend against the budget, our count of posts this cycle and the connected account.

## Settings

```sh
papyrus announcements settings show
papyrus announcements settings check --body-file settings.yaml
papyrus announcements settings update --mode dry_run --body-file settings.yaml
```

The scalars are flags (`--mode`, `--budget`, `--billing-cycle-day`, `--label-confirmed`); the lists and records are the YAML or JSON body: the rules, the prices, the spacing and the edit windows. A flag wins over the body. `settings check` takes the same input and shows the settings as they would be, saving nothing. Every problem is listed in words and nothing is saved when one fails.

## Corrections and withdrawals

```
papyrus announcements correct delivery-9 --text "The corrected post."
papyrus announcements withdraw delivery-9
papyrus announcements retry delivery-9
papyrus announcements posts create delivery-9 --url https://x.com/example/status/1
```

`correct` replaces a Delivery that went with a new one carrying the corrected text, checked like any new Delivery; the old post is deleted as part of it. `withdraw` stops a Delivery that has not gone and deletes a post that did. `retry` puts a failed Delivery back to ready. `posts create` is for a Delivery whose post a person made by hand: it records the address and the person's name.

## Newsletter lists

The same command group holds the site's periodic newsletter and subscription lists (a daily or weekly digest, say). A list has a cadence, a send time and zone, a rule for which Stories qualify, a working document and a rung; its coming issue is one Announcement with an email Delivery, reviewed and released like any Delivery.

```
papyrus announcements lists show               # every list, with the version of the lists
papyrus announcements lists show weekly   # one list's entry; redirect it to weekly.yaml to edit
papyrus announcements lists check weekly --body-file weekly.yaml   # every check a save makes; saves nothing
papyrus announcements lists update weekly --reason "Send at 6" --body-file weekly.yaml
papyrus announcements lists assemble weekly    # make or refill the coming issue now (a draft: it never approves or sends)
```

`check` and `update` both need the whole entry as the body (the entry under `lists.weekly` that `show` prints); there is no `--dry-run`, so `check` is the preview. `update` and `delete` are an editor's or an admin's, a person or an agent acting for one, and keep the reason. A change to a list's time is the next send's, never one already decided. A stored list that still carries a field that was removed (`requireReviewedSource`) is shown as `retired` by `lists show` and `check`, and the next `update` stores the lists without it. `lists assemble` and the email Delivery it makes are drafts: look at them with `deliveries preview` and release with `release` (only a person, unless the review is `none`). More: docs/notifications.md in the repository.

### Newsletter issues: find one, preview it, mail yourself a test

An issue is one email Delivery; its id is the Delivery's id. These commands ask the site's newsletter service, as the Newsletter panel does, for an editor or an admin (an agent in that person's session included).

```
papyrus announcements issues list --list-id weekly --status draft   # id, list, status, send time, counts and the console link of each issue
papyrus announcements issues show DELIVERY                          # one issue: subject, status, who approved it, and its console link
papyrus announcements deliveries preview DELIVERY --html issue.html # the message as it would be sent, written to a file
papyrus announcements deliveries render DELIVERY                    # the exact subject, HTML and text of the issue's email, as it would go; nothing is mailed. Read it and render it at phone and tablet width before any test-send
papyrus announcements deliveries test-send DELIVERY                 # one [Test] copy, to the account you are signed in as; the answer names the address and the message id
papyrus announcements deliveries test-send DELIVERY --to ADDRESS    # to a listed tester instead
papyrus announcements copies show MESSAGE_ID                        # what the mail provider reported for that copy: delivered, delayed, bounced, or not confirmed
papyrus announcements testers list                                    # who else may be sent a test copy
papyrus announcements testers create ADDRESS                          # an admin adds a tester (at most 10)
papyrus announcements testers delete ADDRESS                          # an admin removes a tester
```

`test-send` goes to the email of the signed-in account, or with `--to` to an address an admin put on the tester list, and to no other address, with the real footer (its links point at the site's home page, with an address that says they do nothing), no unsubscribe headers and no send recorded. It never approves, schedules or releases the issue and reaches no reader; the site's postal address must be set. The console link of an issue is its draft editor; say it in your report (the console address comes from `--console-url`, `PAPYRUS_CONSOLE_URL` or the site's `/.well-known/papyrus-site.json`; with none, the link is empty and the answer says so).

## Who may do what

An agent in a signed-in session may run every command here as that person may, `settings update`, `set-budget`, turning announcements on, `set-review`, `set-delivery-review`, `resume`, `retry`, `unlock`, `pins update`, `examples create`, `set-preferred-version`, `posts create`, `withdraw`, `release` and `schedule` included (`--agent NAME` records `{person} via cli (NAME)`; the role, editor or admin, decides what is allowed). The publication's review still decides whether a Delivery goes out. Saving the X app's keys needs an admin. Connecting the X account is a browser step (`papyrus announcements connection show` prints the page), and the CLI never takes a token or secret.
