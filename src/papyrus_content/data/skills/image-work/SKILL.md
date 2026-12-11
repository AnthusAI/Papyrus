---
name: image-work
description: >-
  Use when a Story or Reference needs a picture: finding stock images, generating options from the publication's visual style, choosing, applying or keeping the placeholder.
metadata:
  audience: editor
---

# Image work

> **CLI syntax:** the exact `papyrus` commands, with the flags each takes, are in [agent-cli-guide.md](../../agent-cli-guide.md) (or run `papyrus guide --list`). Do not guess a flag.

This skill is for any agent that adds a picture to a Story or Reference, through the `papyrus images` commands or the `image_*` MCP tools. They are
the same operations, with the same input and the same JSON result.

Read the resolved guidelines first. The agent context pack's `visual_style` layer (`papyrus assignments context-pack --story LINEAGE --profile illustrator`) carries the publication's image
style with the section's own image guidelines laid over it, and the version and hash of each; `papyrus images style resolve` says the same for a use from the command line. The
wording of the style is the site's data: do not add style wording of your own.

Start from the publication's style. `image_profile_resolve` says which image types the publication has for a use (`availableTypes`, each with a plain description and its
allowed sources, best first), which one applies, and where every rule came from. Name an image type for anything inside the article; for a cover or social card you may leave it out
and the publication's default is used and said so. Write a brief about what the picture should show, never about its style: the style comes from the profile. A publication with no
profile gives a `profile_missing` warning, not an error: say so, and do not make up style rules. You may save profile changes with `image_profile_save`, but binding constraints
belong to a person who is an admin: an agent gets `human_required`.

The guidance on when to use stock, when to generate, how to choose, and how review works is written in a later build step. Until then, read the
reference below, and treat a picture you apply without a person as a suggestion: it is not approved.

<!-- generated:image-operations -->
<!-- Generated from src/papyrus_content/images/operations.py. Do not edit by hand; run scripts/generate-image-operations.py. -->

## Reference: the operations

Each operation is a command and a tool with the same input and the same JSON result. Each operation names the lowest rung of the site's agent policy that lets an agent call it; below that rung the gate answers an agent `human_required`, and a person-only operation answers `human_required` or `blocked` at every rung.

| Operation (MCP tool) | Command | What it does | Agent may call | Errors it can return |
| --- | --- | --- | --- | --- |
| `image_profile_get` | `papyrus guidelines show --kind image` | Read the publication's visual style profile, the current version or an older one. | from `observe` | `not_found` |
| `image_profile_resolve` | `papyrus images style resolve` | Show the style that would apply to a Story, section and use, with the layer every field came from. | from `observe` | `constraint_conflict`, `image_type_required`, `image_type_unknown`, `not_found` |
| `image_profile_diff` | `papyrus guidelines versions diff --kind image` | Show what saving a style document would change, without saving it. | from `observe` | `constraint_conflict` |
| `image_profile_save` | `papyrus guidelines save-revision --kind image` | Save a style document as a new profile version. | from `prepare` | `human_required`, `stale_version`, `constraint_conflict` |
| `image_profile_history` | `papyrus guidelines versions list --kind image` | List the profile's versions, newest first, with who changed it and why. | from `observe` | only the common ones |
| `image_profile_init` | `papyrus images style create` | Draft a starting style document from the site's brand, for an editor to correct and save. Saves nothing. | from `observe` | only the common ones |
| `image_profile_example_add` | `papyrus images examples create` | Add an example or an avoid-this picture to the profile, as a new version. | from `prepare` | `human_required`, `image_type_unknown`, `not_found`, `stale_version` |
| `image_profile_example_remove` | `papyrus images examples delete` | Remove an example picture from the profile, as a new version. | from `prepare` | `not_found`, `stale_version` |
| `image_capabilities` | `papyrus images capabilities show` | Say which image models this site can use and whether spending is approved. | from `observe` | only the common ones |
| `image_brief_draft` | `papyrus images (no command offers it yet)` | Work out a starting brief and stock search from a Story's title and deck. | from `observe` | `image_type_required`, `not_found` |
| `image_prompt_preview` | `papyrus images prompt preview` | Show exactly what would be asked of the image model, and what it would cost, without making anything. | from `observe` | `capability_unsupported`, `constraint_conflict`, `generation_not_configured`, `image_type_required`, `image_type_unknown`, `not_found`, `set_needs_person`, `source_not_allowed` |
| `image_search` | `papyrus images (no command offers it yet)` | Find stock pictures for a Story, four at a time. | from `observe` | `image_type_required`, `image_type_unknown`, `not_found`, `source_not_allowed` |
| `image_generate` | `papyrus images generate` | Make pictures from a brief in the publication's style. The pictures arrive later. | from `draft` | `capability_unsupported`, `constraint_conflict`, `generation_not_configured`, `image_type_required`, `image_type_unknown`, `not_found`, `provider_busy`, `set_needs_person`, `source_not_allowed`, `spend_ceiling_exceeded` |
| `image_figure_add` | `papyrus images candidates create --figure PATH` | Record a figure drawn with the publication's figure system as a picture to preview, review and apply. It draws and generates nothing. | from `draft` | `checks_failed`, `image_type_unknown`, `not_found`, `source_not_allowed` |
| `image_upload_create` | `papyrus images uploads create` | Ask for an upload address for one picture of a Story or Reference. Put the bytes there, then add the candidate. Nothing is stored yet. | from `draft` | `not_found` |
| `image_candidate_add` | `papyrus images candidates create` | Bring a picture in as a candidate for a Story or Reference, with its dark twin and its credit. Put the bytes to an upload address first. | from `draft` | `image_type_unknown`, `not_found` |
| `image_round_get` | `papyrus images candidates list` | Read a round of pictures and say whether they are all done. | from `observe` | `not_found` |
| `image_candidate_get` | `papyrus images candidates show` | Read one picture's full record, with a short-lived preview address. | from `observe` | `not_found` |
| `image_list` | `papyrus images (no command offers it yet)` | List the rounds and pictures made for a Story or Reference, newest first. | from `observe` | `not_found` |
| `image_retry` | `papyrus images (no command offers it yet)` | Make a new picture to replace one that failed. The ones that worked stay. | from `draft` | `candidate_closed`, `candidate_not_ready`, `capability_unsupported`, `generation_not_configured`, `not_found`, `provider_busy` |
| `image_iterate` | `papyrus images (no command offers it yet)` | Make new pictures from one you have, with an instruction such as 'less busy'. | from `draft` | `candidate_closed`, `candidate_not_ready`, `capability_unsupported`, `constraint_conflict`, `generation_not_configured`, `not_found`, `provider_busy`, `set_needs_person` |
| `image_select` | `papyrus images candidates select` | Record a picture as the pick. It changes no Story and is not approval. | from `draft` | `candidate_closed`, `candidate_not_ready`, `not_found` |
| `image_unapply` | `papyrus images unapply` | Undo an applied picture: the Story gets a newer version with the cover it replaced, or no cover, or the inline picture taken out. | from `draft` | `not_found`, `stale_version` |
| `image_review` | `papyrus images (no command offers it yet)` | Keep or remove a picture that was added without a person looking at it. Only a person may. | no (human_required) | `human_required`, `not_found`, `stale_version` |
| `image_review_queue` | `papyrus images (no command offers it yet)` | List the pictures that were added without a person, oldest first. | from `observe` | only the common ones |
| `image_apply` | `papyrus images apply` | Put a candidate picture on a Story as its cover or an inline picture: copy it into the site's media and record where it came from. It never publishes. | from `draft` | `candidate_closed`, `candidate_not_ready`, `checks_failed`, `human_required`, `image_type_unknown`, `not_found`, `source_not_allowed`, `stale_version` |
| `image_discard` | `papyrus images candidates discard` | Reject a picture, or a whole round (which keeps the placeholder). The private file is deleted; the record stays. | from `draft` | `candidate_closed`, `not_found` |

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
| `human_required` | A person has to do this one, or approve it; the agent's rung does not let it through. A review request is raised and the run ends asked. | no |  |
| `blocked` | No agent may do this at any rung: it changes policy, budget or accounts. | no |  |
| `set_needs_person` | A set of several pictures is for a person choosing. Unattended work gets one picture. | no |  |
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
| `spend_ceiling_exceeded` | The site's spending ceiling for a round or a day is reached, so this picture was not made. | no | the ceiling |
| `batch_expired` | The picture was not ready within the batch window (24 hours). Nothing was charged. | yes |  |
| `stale_version` | The Story or the Delivery has a newer version than the one you named. Read it again. | no | for a Delivery, replacedBy names the version that replaced the one you read (number, by, at) and head the newest version |
| `locked` | The Delivery is locked for sending, so a late edit is refused until a person unlocks it. | no | lockedAt, lockedVersion |
| `candidate_not_ready` | The picture is still being made. | no |  |
| `candidate_closed` | The picture was already discarded, expired or applied. | no |  |
| `settings_refused` | The announcement settings break a rule, so nothing was saved. | no | code names the rule |
| `unknown_kind` | There is no such kind of guidelines. | no | kinds lists the kinds this site knows |
| `resolver_not_available` | This kind of guidelines is resolved by its own command, not this one. | no | use names the command |
| `document_hash_mismatch` | The stored guideline document does not match its recorded hash, so it was not used. | no | itemId |
| `service_unavailable` | A permission or storage check could not be made. Nothing was changed. | yes |  |
<!-- /generated:image-operations -->
