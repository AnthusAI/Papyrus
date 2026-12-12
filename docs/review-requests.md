# Review requests: flags, soft reviews and hard gates

> **Review Requests** are how automation asks a person to look (a flag, a soft review with a timeout, or a hard gate) without making review a story state. They are listed in the Notification Center. See [feature-names.md](feature-names.md#review-requests-and-the-notification-center).

A step in a site's automation (a procedure, an automation, an AI step) can ask a person to look at an item without making review a story
state. This is PPY-ab6a50; the console page that lists the requests is the [Notification Center](notification-center.md).

## Modes

| Mode | Waits? | At the deadline |
|---|---|---|
| `flag` | Nothing waits. | None. Stays open until acknowledged or withdrawn. |
| `soft_review` | No expiry by default: the request stays open until someone handles it. A caller may pass an explicit deadline (`deadline` or `deadline_days`); then the process waits until it. | Without a deadline, never: it is not timed out and stays in the Notification Center. With an explicit deadline, if nobody answered the request becomes `timed_out` and records "proceeded without review"; the process continues. |
| `hard_gate` | Never proceeds without an explicit answer. No deadline. | Never. |

An answer is `approve`, `acknowledge` (a flag only: nothing was approved, the editor saw it; it counts like the old flag `approve` everywhere downstream, including the `approved` outcome), `reject` or `feedback`, with optional feedback text and an optional steer (`adjust` or `not_this_kind`).

## The model (`ReviewRequest`, in every site's data API)

| Field | Meaning |
|---|---|
| `id` | `rr-<hex>`, or one the caller chooses (raising the same id twice returns the first: idempotent). |
| `subject` | `{type, id}`: `story`, `proposal`, `reference`, `automation_run`, `cyclotron_decision`, `batch` or `delivery` (an announcement Delivery that was not sent). |
| `mode`, `reason`, `ask` | The mode, why (the headline), and what is asked. |
| `raisedBy`, `raisedAt` | The automation, procedure or AI step, and when. |
| `deadline` | Soft reviews only, and only when the caller passes one, to the whole second. Empty means no expiry. |
| `state` | `open`, `answered`, `timed_out`, `withdrawn`. |
| `reviewStateKey` | `review#<state>` (the tenant in front on a shared stack), on every request: the partition of the state index. |
| `dueAt` | The deadline of an open soft review that has one; absent on everything else. The time its follow-up timer wakes for. |
| `answer` | `{decision, feedback, steer, by, at}`. |
| `links` | Items in the request or URLs. For a batch these are the ideas filed in that run, as `story` links by lineage id (older batches linked Proposals). |
| `history` | The audit trail of this request: raised, answered, timed_out ("proceeded without review"), applied, withdrawn. |
| `appliedIn` | `{runId, by, at}`: the run that used the steering. |

Also `ReviewReadMark` (per-user read state, id `<userSub>#<requestId>`) and `ReviewRecipientRule` (who is told). Editors read, create and
update requests; admins also delete. Neither is readable by guests or the identity pool. Operators use the same lane as the other models
(`PAPYRUS_GRAPHQL_AUTH=iam`); automations and procedures raise through their managed IAM roles or the operator CLI.

The audit trail lives on the request. A line on the *item's* own trail (the story's history) is a follow-up.

An answer's note (and a draft's Why, kept on its link and in the answer's `drafts`) can be changed after the answer without reopening the request: the console writes it with the condition that the request is still in the state it read, and adds a `reason_edited` history entry. See [the reason, in any order](notification-center.md#the-reason-in-any-order).

## The deadline is a follow-up timer; reads are by index (PPY-9b8e59)

Nothing is checked on read and nothing polls. Raising a soft review with a deadline sets one follow-up timer ([follow-up timers](follow-up-timers.md#soft-review-deadlines-ppy-9b8e59)); a soft review with a deadline is refused when the caller has no timers to set. At the deadline the timer's wake starts the engine procedure `review_deadline` with no adopted agent, which reads the request again and, only if it still waits for that deadline, records `timed_out` ("proceeded without review") in one write conditional on `state = open`. An answer or a withdrawal before the deadline clears `dueAt` (and the timer, when the caller holds the site's timers), so the wake does nothing. A deadline whose wake was lost is Overdue on Today and its wake is sent again with the same key.

Every read goes to the index `reviewRequestsByState` (`listReviewRequestsByReviewStateKeyAndUpdatedAt`): `list_reviews` reads the partition of the state it is asked for (each state's partition when none is named), steering reads the answered partition, the curation flag the open one, and the Notification Center reads every open request and the decided ones most recently decided first. The publish gate reads its requests by id, and recipient rules are read by id (their ids are their scope and key). Nothing lists the table, except `papyrus reviews backfill-state-index`, run once per site when it takes the index ([releasing](releasing.md#review-request-deadlines-are-timers-the-state-index-ppy-9b8e59)).

## Python library (`papyrus_content.review_requests`)

```python
from papyrus_content import review_requests as rr
client = create_authoring_client()[0]

request = rr.raise_review(client, subject={"type": "story", "id": story_id}, mode="soft_review",
                          reason="Check the headline", raised_by="procedure:copy-editor", deadline_days=3,
                          deadline_timers=ReviewDeadlineTimers.from_environment(os.environ, appsync_endpoint=client.endpoint))
result = rr.wait_for_review(client, request["id"], poll_seconds=60)      # blocks as the mode says
result["outcome"]   # approved | rejected | feedback | proceeded_without_review | withdrawn | waiting (a flag)
```

* `review_gate(client, ..., wait=True)` raises and waits in one call.
* `wait_for_review`: a flag returns at once; a soft review returns at the answer or, once its deadline timer has run, with `proceeded_without_review`; a hard
  gate returns only on an answer or a withdrawal. `max_wait_seconds` on a hard gate raises `ReviewStillOpen` and leaves it open. A
  CLI-run process polls; full resumable gates in the run contract come later.
* `answer_review`, `withdraw_review` (both take `deadline_timers=` to delete the timer), `list_reviews`, `get_review`, `on_deadline_wake` (what the deadline wake runs).

### Steering read-back (generic)

Whatever raised a request reads what editors said, and records that it used it:

```python
for note in rr.steering_for(client, raised_by="idea-pipeline"):    # answered with feedback, a steer, or a reject; not yet applied
    use(note["feedback"], note["steer"], note["subject"])
    rr.mark_applied(client, note["requestId"], run_id=this_run_id, by="idea-pipeline")
```

`mark_applied` is what the console shows as "You steered X, applied in run Y".

### The idea pipeline hook

Synthesis raises ONE soft review per run:

```python
rr.raise_batch_review(client, raised_by="idea-pipeline", batch_id=run_id, idea_ids=[idea["itemLineageId"] for idea in ideas])
# reason: "3 new story ideas to review"; subject {type: batch, id: run_id}; each idea is a `story` link;
# no deadline unless deadline_days=... is passed; idempotent per batch_id.
```

The batch is decided on the Stories board, not on the request: an editor accepts an idea by moving it forward and declines it by moving it to `spiked` with a reason. In the Notification Center the batch is one card with a link to the Idea column and no Accept or Reject ([notification-center.md](notification-center.md)). The next run reads those stage moves as feedback.

At the start of the next synthesis (and digest) run, call `steering_for(client, raised_by="idea-pipeline")` and feed the feedback in as input,
then `mark_applied`. A batch that was answered on the request itself comes back as a steering entry (for example with `decision: "reject"`).

## CLI

```
papyrus reviews list [--state open] [--mode hard_gate] [--raised-by NAME] [--json]
papyrus reviews show --id ID
papyrus reviews raise --subject-type T --subject-id ID --mode flag|soft_review|hard_gate --reason TEXT [--ask TEXT]
                      [--raised-by NAME] [--deadline ISO | --deadline-days N] [--links JSON] [--id ID] [--wait [--max-wait-seconds N]]
papyrus reviews answer --id ID --decision approve|acknowledge|reject|feedback [--feedback TEXT] [--steer adjust|not_this_kind]
papyrus reviews withdraw --id ID [--note TEXT]
papyrus reviews wait --id ID [--poll-seconds N] [--max-wait-seconds N]
papyrus reviews list-steering [--raised-by NAME] [--all]        # unapplied steering, for a step to read
papyrus reviews mark-applied --id ID --run RUN_ID
papyrus reviews show-recipients [--mode M] [--automation A]     # who would be told
papyrus reviews show-recipients --set --scope default|mode|automation [--key K] [--roles editor,admin] [--emails a@x,b@y]
papyrus reviews backfill-state-index [--apply]                   # once per site, when it takes the state index
```

## The publish gate

Two rules use `hard_gate` requests as the publish gate; both live in `src/papyrus_content/publish_gate.py` and share one request per version.

- **An agent's change to a live Story, on every site** (Ryan, 2026-12-11). When the caller declared itself an agent (`actorKind` agent: the command line's `PAPYRUS_PROVENANCE`, the hosted tools' provenance, a procedure run) and the Story already has a published version, publishing a new version (a dated correction included), unpublishing, retiring and scheduling a new version are not applied. The answer is `approval-required` with the request's id; nothing public changed. The request's `reason` and `ask` name the Story, the version and what would change (title, blurb, body, picture). A Story's first publish keeps the site's setting below; a translation is exempt (it follows its original, which a person approved, and translations have no human review). There is no site setting for this rule.
- **A site whose [publish approval](how-a-publish-flows.md#a-site-can-require-a-persons-approval-to-publish) is `required`** (PPY-8c5438): any publish without a signed-in person waits for one.

`publish_item` (and `unpublish_item`, for the first rule) refuses unless the call carries a signed-in person (`approved_by`: the console's Publish and live Save, through the content-actions function's Cognito identity; for an unpublish, a caller that is not an agent) or a person already approved a request for that version. Otherwise it raises one request and stops:

| Field | Value |
|---|---|
| `id` | `rr-publish-<hash of the item record id and its content hash>` (`rr-unpublish-...` for taking a live version down); a later request about the same version, after one was withdrawn, adds `-2`, `-3`. The gate reads them by id in that order until one is missing; it never lists the requests. |
| `subject` | `{type: story, id: <lineage id>}`; the item record is a link labelled `version N`. |
| `mode`, `raisedBy` | `hard_gate`, `publish-gate`. |

**Approving it in the console publishes that version at once** (or takes the page down, for an `rr-unpublish-` request): the Notification Center saves the answer, then calls `publishItem` (or `unpublishItem`) with `approvedRequestId`, and the function checks that the request is the gate's, approved by a person, and about the version's current record and text (`require_approved_request`); otherwise nothing is published and the answer is `approval-stale`. An agent's retry of the same version is let through by the approval too, and finds nothing left to do. Reject it, or answer with feedback, and the version stays unpublished with the code `approval-rejected` until its text changes. A person's own publish settles an open request as approved, recorded as `approver: person`. Only a person's approval counts: an answer whose `by` starts with `agent:` is read as an agent's and does not open the gate, and `reviews answer` refuses a publish-gate request on the command line and the hosted tools. The site setting is an enum that can grow (delegated approval is a separate task), and each approval records its approver kind. The setting is read and set with `papyrus system config show|set`.

## The adoption gate

An agent cannot adopt an automation onto a responsibility; it asks, and a person answers (`src/papyrus_content/automation_adoption.py`, docs/automations.md "Adopting an automation"). `papyrus procedures adopt` from a command line or the hosted tools files one `hard_gate` request with the id `rr-adopt-<automation id>-<responsibility>` (a later one, after a withdrawal, adds `-2`), `raisedBy` `adoption-gate`, subject `{type: automation, id}` and, when the agent asked for a rung, a link of type `adopt-rung`. It reuses the publish gate's rule (`publish_gate._person_approval`): a person's approval is the only one that counts, an open request is reused, a refusal answers `approval-rejected`. **Approving it in the Notification Center adopts the automation** (and sets the rung) through `adoptAutomation` with `approvedRequestId`; the function checks the caller is an admin at the newsroom and `require_approved_adoption` checks the request is the gate's, approved by a person and about this automation and responsibility. `reviews answer` refuses an adoption request, and the MCP App shows it under Approvals with no answer control.

## Recipients (site configuration, no code change)

`ReviewRecipientRule` rows, resolved most specific first: the automation's rule, then the mode's, then the `default` rule, then the site
owner (`PAPYRUS_SITE_OWNER_EMAIL`), and if that is not set, the site's admins. A rule lists roles (`editor`, `admin`, resolved to the active
holders in the site's user list) and optional extra emails. Change them with `papyrus reviews show-recipients --set`. Addresses live in the
site's data, never in the repository.

## Email

**Not in v0.** The site's SES setup is the newsletter plugin's: it sends from the newsletter sender with subscriber unsubscribe handling and
an IAM policy limited to that identity, so it is not a staff transactional path. Sending "one email per new hard gate" needs a staff mail
sender. The recipient resolution above is ready for it.

## What a site must deploy or configure

* Deploy the data API (the three new models). No other infrastructure. A site that takes the state index runs `papyrus reviews backfill-state-index --apply` once.
* Optionally set recipient rules and `PAPYRUS_SITE_OWNER_EMAIL` (only used when email is added).
* Editors and admins already in the user list can answer; no new groups.
