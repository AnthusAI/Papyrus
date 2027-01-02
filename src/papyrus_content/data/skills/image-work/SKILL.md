---
name: image-work
description: >-
  Use when a Story or Reference needs a picture: finding stock images, generating options from the publication's visual style, choosing, applying or keeping the placeholder.
metadata:
  audience: editor
  summary: Finding, generating, choosing and applying a cover or a photograph in the publication's own style.
  when:
    - step: illustration
    - group: images
    - after: images candidates create
      file: references/credit.md
---

# Image work

> **CLI syntax:** the exact `papyrus` commands, with the flags each takes, are in `papyrus guide make-a-cover-image` and `papyrus guide add-a-picture` (`papyrus guide --list` lists every guide). Do not guess a flag.

This skill is for any agent that adds a picture to a Story or Reference with the `papyrus images` commands, on the command line or on the papyrus tools:
the same commands, with the same input and the same JSON result.

Read the resolved guidelines first. `papyrus guidelines context show --story LINEAGE` points to every writing and image guideline that applies to the Story. The agent context pack's `visual_style` layer (`papyrus assignments context-pack --story LINEAGE --profile illustrator` (command line only)) carries the publication's image
style with the section's own image guidelines laid over it, and the version and hash of each; `papyrus images style resolve` says the same for a use. The
wording of the style is the site's data: do not add style wording of your own.

Start from the publication's style. `papyrus images style resolve` says which image types the publication has for a use (`availableTypes`, each with a plain description and its
allowed sources, best first), which one applies, and where every rule came from. Name an image type for anything inside the article; for a cover or social card you may leave it out
and the publication's default is used and said so. Write a brief about what the picture should show, never about its style: the style comes from the profile. A publication with no
profile gives a `profile_missing` warning, not an error: say so, and do not make up style rules. You may save profile changes with `papyrus guidelines save-revision --kind image`, but binding constraints
belong to an admin, a person or an agent in the admin's session.

`papyrus images generate` works the same over the connector as at a command line. It does every refusal first (no approved model, spending not approved, a spending ceiling, the style's rules, an approved model whose provider has no key on this site) and answers at once with the round id and its pictures `running`; the pictures are made in the background. Read the round with `papyrus images candidates list ROUND` until `done` is true: each picture is `ready` or `failed` with a reason, and a round is never left running. Give `--request-id` so that a retry after a lost answer gives the first round back instead of paying twice.

The guidance on when to use stock, when to generate, how to choose, and how review works is written in a later build step. Until then, read the
reference below, and treat a picture you apply without a person as a suggestion: it is not approved.

## When you cannot get the picture yourself

A picture behind a sign-in, on the person's computer or in a chat attachment is a file you cannot fetch. Say so in one plain sentence, run `files request` to offer the upload box, and never ask the person to find a workaround (a screenshot, a pasted address that needs a sign-in, a description to draw from). `files request --purpose WHAT_FOR --accept image --story LINEAGE --image-type KEY` (or `--reference`) reads and writes nothing; only pictures are accepted so far. The person gives you the file itself, and it reaches the site as a private candidate through the same commands as any other picture, so nothing is public until `images apply`:

- In a host that draws the Papyrus app, `files request` opens an upload view: the person drops the picture there, says who made it (or ticks that it is ours), and you are given the candidate id.
- Otherwise the answer is one line, and the person runs `papyrus images candidates create --story LINEAGE --image-type KEY --file PATH` with `--ours` or `--credit`, on the command line where the file is. A host whose app is not allowed to reach the site's storage says this itself.

Either way, the next step is yours: read the candidate with `papyrus images candidates show`, then apply it.

<!-- generated:image-operations -->
<!-- Generated from src/papyrus_content/images/operations.py. Do not edit by hand; run scripts/generate-image-operations.py. -->

## Reference: the operations

Each command gives the same input and the same JSON result on the command line and on the papyrus tools; one the hosted tools do not run says (command line only). Each names the lowest rung of the site's agent policy that lets an agent call it; below that rung the gate answers an agent `human_required`, and a person-only command answers `human_required` or `blocked` at every rung.

| Command | What it does | Agent may call | Errors it can return |
| --- | --- | --- | --- |
| `papyrus guidelines show --kind image` | Read the publication's visual style profile, the current version or an older one. | from `observe` | `not_found` |
| `papyrus images style resolve` | Show the style that would apply to a Story, section and use, with the layer every field came from. | from `observe` | `constraint_conflict`, `image_type_required`, `image_type_unknown`, `not_found` |
| `papyrus guidelines versions diff --kind image` | Show what saving a style document would change, without saving it. | from `observe` | `constraint_conflict` |
| `papyrus guidelines save-revision --kind image` | Save a style document as a new profile version. | from `prepare` | `human_required`, `stale_version`, `constraint_conflict` |
| `papyrus guidelines versions list --kind image` | List the profile's versions, newest first, with who changed it and why. | from `observe` | only the common ones |
| `papyrus images style create` | Draft a starting style document from the site's brand, for an editor to correct and save. Saves nothing. | from `observe` | only the common ones |
| `papyrus images examples create` | Add an example or an avoid-this picture to the profile, as a new version. | from `prepare` | `human_required`, `image_type_unknown`, `not_found`, `stale_version` |
| `papyrus images examples delete` | Remove an example picture from the profile, as a new version. | from `prepare` | `not_found`, `stale_version` |
| `papyrus images capabilities show` | Say which image models this site can use and whether spending is approved. | from `observe` | only the common ones |
| `papyrus images prompt preview` | Show exactly what would be asked of the image model, and what it would cost, without making anything. | from `observe` | `capability_unsupported`, `constraint_conflict`, `generation_not_configured`, `image_type_required`, `image_type_unknown`, `not_found`, `set_needs_person`, `source_not_allowed` |
| `papyrus images generate` | Make pictures from a brief in the publication's style. The pictures arrive later. | from `draft` | `capability_unsupported`, `constraint_conflict`, `generation_not_configured`, `image_type_required`, `image_type_unknown`, `not_found`, `provider_busy`, `set_needs_person`, `source_not_allowed`, `spend_ceiling_exceeded` |
| `papyrus images candidates create --figure PATH` | Record a figure drawn with the publication's figure system as a picture to preview, review and apply. It draws and generates nothing. | from `draft` | `checks_failed`, `image_type_unknown`, `not_found`, `source_not_allowed` |
| `papyrus images uploads create` | Ask for an upload address for one picture of a Story or Reference. Put the bytes there, then add the candidate. Nothing is stored yet. | from `draft` | `image_type_unknown`, `not_found`, `source_not_allowed` |
| `papyrus images candidates create` | Bring a picture in as a candidate for a Story or Reference, with its dark twin and its credit. Put the bytes to an upload address first. | from `draft` | `image_type_unknown`, `not_found` |
| `papyrus images candidates list` | Read a round of pictures and say whether they are all done. | from `observe` | `not_found` |
| `papyrus images candidates show` | Read one picture's full record, with a short-lived preview address. | from `observe` | `not_found` |
| `papyrus images candidates select` | Record a picture as the pick. It changes no Story and is not approval. | from `draft` | `candidate_closed`, `candidate_not_ready`, `not_found` |
| `papyrus images unapply` | Undo an applied picture: the Story gets a newer version with the cover it replaced, or no cover, or the inline picture taken out. | from `draft` | `not_found`, `stale_version` |
| `papyrus images apply` | Put a candidate picture on a Story as its cover or an inline picture: copy it into the site's media and record where it came from. It never publishes. | from `draft` | `candidate_closed`, `candidate_not_ready`, `checks_failed`, `human_required`, `image_type_unknown`, `not_found`, `source_not_allowed`, `stale_version` |
| `papyrus images candidates discard` | Reject a picture, or a whole round (which keeps the placeholder). The private file is deleted; the record stays. | from `draft` | `candidate_closed`, `not_found` |

Every operation may also return: `invalid_input`, `not_authorized`, `service_unavailable`, `not_implemented`.

### Every result

Success: `{"ok": true, "op": "...", "publication": "...", "result": {...}, "warnings": []}`. Failure: `{"ok": false, "op": "...", "error": {"code": "...", "message": "...", "retryable": false, "details": {}}}`. The command prints this JSON; it exits 0 on success and 2 on any error.

### Errors

| Code | Meaning | Retry? | Details |
| --- | --- | --- | --- |
| `invalid_input` | The request does not fit the operation's input. | no | path names the field |
| `unknown_operation` | There is no image operation by that name. | no | operation, or command for the CLI |
| `not_implemented` | This operation is described but not built yet. | no | operation |
| `not_authorized` | You are not an editor or admin of this site, or the grant lacks the permission. | no |  |
| `human_required` | An unattended agent run reached something its rung does not let it through. A review request is raised and the run ends asked. A person, or an agent in a signed-in session, is never refused this way. | no |  |
| `would_do` | The agent is at the rung observe, the dry run: the call did not happen, and the run records it as what it would have done. No review request is raised. | no |  |
| `blocked` | No agent may do this at any rung: it changes policy, budget or accounts. | no |  |
| `set_needs_person` | Unattended work gets one picture; an agent in a signed-in session may ask for a set. | no |  |
| `not_found` | No such Story, Reference, round or picture in this publication. | no |  |
| `constraint_conflict` | The request asks for something one of the publication's rules forbids. | no | the constraint |
| `image_type_required` | This request has to name an image type: an inline picture, or a use with no default, did not. | no | choices lists the publication's image types for that use, with their descriptions |
| `image_type_unknown` | There is no such image type in this publication's profile, or it has been retired. | no | choices lists the publication's image types for that use, with their descriptions |
| `source_not_allowed` | This image type does not allow that way of getting a picture. | no | allowed lists the type's sources in order, and where their rules live |
| `checks_failed` | A check failed, so the picture cannot be applied. | no | checks lists which |
| `generation_not_configured` | No approved image model is set up for this site, so nothing was made. | no | how to configure it |
| `capability_unsupported` | The configured model cannot do what was asked. | no | alternatives lists fallbacks the caller may opt into |
| `provider_failed` | The image provider refused or failed. | yes | providerMessage, retryable |
| `provider_busy` | The image provider is busy. Try again shortly. | yes | retryAfterSeconds |
| `spend_ceiling_exceeded` | The site's spending ceiling for a round or a day, or its AI budget, is reached or would be exceeded, so this picture was not made. | no | the ceiling |
| `batch_expired` | The picture was not ready within the batch window (24 hours). Nothing was charged. | yes |  |
| `stale_version` | The Story or the Delivery has a newer version than the one you named. Read it again. | no | for a Delivery, replacedBy names the version that replaced the one you read (number, by, at) and head the newest version |
| `locked` | The Delivery is locked for sending, so a late edit is refused until a person unlocks it. | no | lockedAt, lockedVersion |
| `candidate_not_ready` | The picture is still being made. | no |  |
| `candidate_closed` | The picture was already discarded, expired or applied. | no |  |
| `settings_refused` | The announcement settings break a rule, so nothing was saved. | no | code names the rule |
| `search_refused` | The site did not run the X search, and nothing was posted. The code says why: not granted, not enabled, over the allowance, a Reference that does not qualify, a repeated request id, or X's refusal. | no | code names the reason |
| `unknown_kind` | There is no such kind of guidelines. | no | kinds lists the kinds this site knows |
| `resolver_not_available` | This kind of guidelines is resolved by its own command, not this one. | no | use names the command |
| `document_hash_mismatch` | The stored guideline document does not match its recorded hash, so it was not used. | no | itemId |
| `service_unavailable` | A permission or storage check could not be made. Nothing was changed. | yes |  |
<!-- /generated:image-operations -->
