# Images

Every image action is one operation in one table, `src/papyrus_content/images/operations.py`. The `papyrus images` commands, the `image_*` MCP tools, the newsroom's TypeScript types,
the `image-work` skill's reference and this page are generated from it, so they cannot disagree. The design is in `project/wiki/image-toolchain.md`.

**Adding or changing an operation:** edit the table, then run `python scripts/generate-image-operations.py`. A test fails when a generated file is out of date.

Operations are built one step at a time. The five style profile operations (`image_profile_get`, `image_profile_resolve`, `image_profile_diff`, `image_profile_save`, `image_profile_history`) are built:
they read and save the publication's visual style profile and resolve it for a Story ([image style profiles](image-style-profiles.md)). The rest still answer `not_implemented`; later build steps fill them in.
Example add and remove are step 3. The newsroom and MCP reach the same operations through the `imageRead` and `imageWrite` fields of the `image-service` function; see [image style profiles](image-style-profiles.md#the-door-the-image-service-function).

On the command line the profile operations run on the signed-in lane (`papyrus login`): each call acts as the person who signed in, so the backend applies their own rights.
An agent in a signed-in session may save a style document and change a binding constraint when the session is an admin's.

## Bringing a picture in with sign-in only (PPY-99b0d1)

An editor, or an agent working for one, brings a picture in as a candidate for a Story or Reference with only a sign-in: no AWS credentials, and nothing written to the site's media.
`image_upload_create` (`papyrus images uploads create`) answers with a private upload address; the caller puts the file's bytes there; `image_candidate_add`
(`papyrus images candidates create`) completes the upload and records an ImageCandidate with origin `upload`. With `--figure figure.json` the same command records a drawn figure
(`image_figure_add`, origin `figure`). On the command line only, `--file` and `--dark-file` do the address, the `PUT` and the candidate in one command; the hosted tools never take a
file path. The exact commands for a file, an address and a figure are in `papyrus guide add-a-picture`.

- **The address** is the existing attachment upload (`amplify/functions/model-attachment-upload`, role `image_candidate_file`): a private key built from the Story and the file's SHA-256,
  signed for the media type and the length, good for ten minutes. Nothing here holds a storage permission: the caller's own token makes every call, and the upload function checks the stored
  length and SHA-256 when the upload is completed.
- **The stored bytes decide**, never the caller (`src/papyrus_content/images/picture_checks.py`): the type is read from the first bytes (PNG, JPEG, GIF, WebP, AVIF or SVG, the Story-picture set of
  `story_images.py`), the picture must decode and stay inside the size and pixel limits, its width and height are recorded, and a dark twin's shape must be within 0.5% of the light picture's.
  A file that fails is deleted and no candidate is recorded. The same picture brought in twice is one file and one candidate. SVG is allowed from an editor's own upload; the safe fetch of a
  picture from a web address (below) refuses it.
- **Provenance** is on the candidate: its origin, the person (or the agent, with the agent's declared product), what it came in through (`cli` or `mcp`), when, the SHA-256 of each file, the source
  address, the credit and licence, and whether it is ours or a third party's. A picture that is not ours needs its credit. `papyrus images candidates show` returns it with short-lived preview
  addresses of the picture and its dark twin.
- **Authorization** is editor or admin, and for an agent from the `draft` rung, like `image_figure_add`. Another publication's Story is `not_found` and no address is issued.
- **The size limit** is one constant (`src/papyrus_content/picture_limits.py`, mirrored by `lib/images/picture-limits.ts`), used by the newsroom's Insert image, the example pictures, the upload
  function and these operations. It stays 10 MB, with the measurement written beside it: the renditions function's memory is set by decoded pixels (about 18 MB for each megapixel), not by file
  size, so the pixels are capped too, at 100 million, and a side at WebP's 16,383.

### A picture from a web address (PPY-24a00d)

An agent that holds an address and not a file runs `papyrus images candidates create --story L --image-type K --url A [--dark-url A2] --credit T [--licence T]`: the same `image_candidate_add`
operation, with origin `url`. The server fetches the address into the private candidate prefix, judges the bytes with the checks above and records the candidate with the address as its
`sourceUrl`. The fetch is one module, `src/papyrus_content/images/safe_fetch.py`, which the localising of a Story's outside pictures (PPY-f1e4c4) uses as well. It runs in the image-service
function (`amplify/functions/image-service/`) and never in the tools function: on the command line and on the hosted tools the operation is sent through the `imageWrite` door with the
person's own token, and the function runs it as that person. The function needs no new permission: it writes the bytes under the payload prefix it already holds
(`newsroom/payloads/item/`), and it reaches the public internet because it is not in a private network. It carries Pillow to decode the picture before anything is stored, and 3,008 MB of memory,
which is what decoding a picture of the 100 million pixel limit costs. The picture needs a credit, and the address is recorded as its source, so `--ours` and `--source-url` do not go with `--url`. The tool records
the licence text it is given and decides nothing about copyright. The same address fetched twice with the same bytes is one candidate. `--dry-run` fetches nothing: it answers with the addresses it
would fetch and the candidate prefix, and refuses what can be refused without the network.

#### What the fetch refuses

- **Anything but https.** `http`, `ftp` and every other scheme, an address with a user name or password (no credentials are sent), and any port but 443.
- **Any host that is not public.** The name is resolved once for each address the fetch visits, and every address it gives must be public: IPv4 and IPv6, written as a number or as a name, and
  an IPv4 address inside an IPv6 one (mapped, NAT64, 6to4) counts as the IPv4 address. Refused are loopback, private (RFC 1918 and unique local), link-local (the metadata address 169.254.169.254 is
  in it), carrier-grade NAT, multicast, unspecified, documentation, benchmarking, reserved and the other special-use ranges of RFC 6890 and its IPv6 counterpart (`REFUSED_RANGES` in the module).
  A name with even one such address is refused whole. The connection then goes to an address that was checked, with the host name only for TLS, so a second lookup cannot change the target.
- **A redirect to any of the above.** Every redirect goes through the same checks before anything is requested from it. A repeated address is a loop and is refused. At most three redirects are
  followed: a picture is a hop or two from its host (a moved file, then a CDN), and each further hop is another host to resolve and wait for inside the ten second deadline.
- **A body over the size limit.** The body is streamed and reading stops at 10 MB; the declared length is not trusted. The picture must still pass the decode, pixel and side limits above.
- **A type that is not a picture.** The type is read from the bytes, never from the server's `Content-Type`: an HTML page labelled `image/jpeg` is refused, and a JPEG labelled `text/html` is taken.
- **SVG.** A stranger's SVG can carry script, so none is taken from an address. Download it, look at it and bring it in as a file, which stays allowed.
- **A slow or silent server.** Five seconds for each read and ten for the whole fetch.
- **A picture with no credit**, or one marked `--ours`: a picture from the web is somebody else's.

Nothing is sent but a plain client name (`PapyrusPictureFetch/1`): no cookies, no credentials, no referrer, no forwarded headers, and nothing the server sets is kept. A refusal stores nothing.

## Putting a picture on a Story with sign-in only (PPY-c0f89e)

`image_apply` (`papyrus images apply`) and `image_unapply` (`papyrus images unapply`) run in the image function for every caller: the newsroom, the command line and the hosted tools.
The caller needs only their sign-in. The command line and the tools function send one `imageWrite` call with the person's own token (`src/papyrus_content/images/apply_door.py`);
the function (`apply.py`, `apply_server.py`) copies the candidate's file, and its dark twin, from the private candidate prefix to `media/<srcPath>`, and saves the Story's next version.
It never publishes: the copy raises the storage event the renditions function already answers.

- **Where the file goes.** `story_images.src_path_for` names it from the Story's id and the candidate's original file name (`assets/<id>/cover.png`, the eight hex characters of its lineage id from `story_public_id.story_asset_folder`; the console's `storyAssetFolder` makes the same folder). The folder is never the slug, so a slug change cannot strand a Story's files or share a folder with a later Story that takes the old slug. A picture already stored keeps its path; only new files use the id folder and `renditions.media_key_for_source`
  makes the key, the one place a picture's key is built. A name that holds other content is numbered `-2`, `-3`; a key is written only if nothing holds it (a conditional put), so a file is never
  overwritten, and the same content keeps its path. If the copy succeeds and the save is refused (the Story moved on between the read and the save), the copied file stays: it is named by its content,
  a retry reuses it and no row points at it.
- **One conditional save.** The new Item version, the superseding of the current one, its activity event and the `MediaAsset` rows of every picture it names (the new ones and those carried forward
  from earlier versions) are one DynamoDB transaction (`mcp_story_transaction.py`), conditional on the current version. A stale `--version-id` is `stale_version` and changes nothing.
- **What a cover and an inline picture do.** `--use cover` sets front matter `image` (and `imageDark`), `imageAlt` and the `coverImage` record, clears the older card pictures, makes an `ogImage` that
  named the old cover follow the new one, and puts the picture's `::image` line where the earlier cover's line was (or above the body). `--use inline` adds an `::image{src srcDark alt caption credit}` line: by default at the end of the first section (the opening text before the first heading below the title, or the first heading's section when the text opens with one; at the end when there is no later heading), `--after-heading "Heading text"` puts it right below that heading and `--after-paragraph N` after the Nth prose paragraph; a heading or number the Story does not have is refused before anything is copied, listing the headings.
  The cover row records what it replaced (the front matter values and the body line), which is what `images unapply` puts back; an inline picture's line is taken out.
- **Credit.** The credit comes from the candidate: a third-party picture is applied with its credit, our own figure with none. A candidate that is not ours and has no credit is refused. A site that
  requires dark figures (the design system's `requireDarkFigures`) refuses a figure with no dark twin, as the folder command does.
- **Provenance and review.** The `MediaAsset` row records the candidate's origin, who brought it in and through what, who applied it, through what and which agent (read from the token's sign-in client
  and the verified provenance declaration, as a Story save's are), the SHA-256, the source address, the credit and licence, and the review state: `human-verified` only when a person who looked says so
  with `--reviewed`, otherwise `unreviewed`, with the site's `imageReview` setting beside it. An agent's apply is never `human-verified`.
- **Permissions** (`amplify/functions/image-service/wire.ts`, `amplify/site-backend.ts`): the image function holds `GetObject` and `PutObject` on `media/assets/*` (it reads a key to see what it holds,
  and deletes nothing) and read on the candidate prefix, the Story tables' transaction rights and the sign-in client ids. The hosted tools function holds no storage write at all
  (`scripts/picture-storage-grants.ts` prints both grants from the real wiring, and `test-mcp-tools-infra.ts` and `test-image-service-backend.ts` assert them). The function carries the stories commands'
  Python requirements (the Markus library derives the body) and the memory the web-address fetch needs (3,008 MB).

<!-- generated:image-operations -->
<!-- Generated from src/papyrus_content/images/operations.py. Do not edit by hand; run scripts/generate-image-operations.py. -->

## Operations

| Operation (MCP tool) | Command | Effect | What it does |
| --- | --- | --- | --- |
| [`image_profile_get`](#image-profile-get) | `papyrus guidelines show --kind image` | read | Read the publication's visual style profile, the current version or an older one. |
| [`image_profile_resolve`](#image-profile-resolve) | `papyrus images style resolve` | read | Show the style that would apply to a Story, section and use, with the layer every field came from. |
| [`image_profile_diff`](#image-profile-diff) | `papyrus guidelines versions diff --kind image` | read | Show what saving a style document would change, without saving it. |
| [`image_profile_save`](#image-profile-save) | `papyrus guidelines save-revision --kind image` | write | Save a style document as a new profile version. |
| [`image_profile_history`](#image-profile-history) | `papyrus guidelines versions list --kind image` | read | List the profile's versions, newest first, with who changed it and why. |
| [`image_profile_init`](#image-profile-init) | `papyrus images style create` | read | Draft a starting style document from the site's brand, for an editor to correct and save. Saves nothing. |
| [`image_profile_example_add`](#image-profile-example-add) | `papyrus images examples create` | write | Add an example or an avoid-this picture to the profile, as a new version. |
| [`image_profile_example_remove`](#image-profile-example-remove) | `papyrus images examples delete` | write | Remove an example picture from the profile, as a new version. |
| [`image_capabilities`](#image-capabilities) | `papyrus images capabilities show` | read | Say which image models this site can use and whether spending is approved. |
| [`image_brief_draft`](#image-brief-draft) | `papyrus images (no command offers it yet)` | read | Work out a starting brief and stock search from a Story's title and deck. |
| [`image_prompt_preview`](#image-prompt-preview) | `papyrus images prompt preview` | read | Show exactly what would be asked of the image model, and what it would cost, without making anything. |
| [`image_search`](#image-search) | `papyrus images (no command offers it yet)` | read | Find stock pictures for a Story, four at a time. |
| [`image_generate`](#image-generate) | `papyrus images generate` | spend | Make pictures from a brief in the publication's style. The pictures arrive later. |
| [`image_figure_add`](#image-figure-add) | `papyrus images candidates create --figure PATH` | write | Record a figure drawn with the publication's figure system as a picture to preview, review and apply. It draws and generates nothing. |
| [`image_upload_create`](#image-upload-create) | `papyrus images uploads create` | write | Ask for an upload address for one picture of a Story or Reference. Put the bytes there, then add the candidate. Nothing is stored yet. |
| [`image_candidate_add`](#image-candidate-add) | `papyrus images candidates create` | write | Bring a picture in as a candidate for a Story or Reference, with its dark twin and its credit. Put the bytes to an upload address first. |
| [`image_round_get`](#image-round-get) | `papyrus images candidates list` | read | Read a round of pictures and say whether they are all done. |
| [`image_candidate_get`](#image-candidate-get) | `papyrus images candidates show` | read | Read one picture's full record, with a short-lived preview address. |
| [`image_list`](#image-list) | `papyrus images (no command offers it yet)` | read | List the rounds and pictures made for a Story or Reference, newest first. |
| [`image_retry`](#image-retry) | `papyrus images (no command offers it yet)` | spend | Make a new picture to replace one that failed. The ones that worked stay. |
| [`image_iterate`](#image-iterate) | `papyrus images (no command offers it yet)` | spend | Make new pictures from one you have, with an instruction such as 'less busy'. |
| [`image_select`](#image-select) | `papyrus images candidates select` | write | Record a picture as the pick. It changes no Story and is not approval. |
| [`image_unapply`](#image-unapply) | `papyrus images unapply` | write | Undo an applied picture: the Story gets a newer version with the cover it replaced, or no cover, or the inline picture taken out. |
| [`image_review`](#image-review) | `papyrus images (no command offers it yet)` | write | Keep or remove a picture that was added without a person looking at it. |
| [`image_review_queue`](#image-review-queue) | `papyrus images (no command offers it yet)` | read | List the pictures that were added without a person, oldest first. |
| [`image_apply`](#image-apply) | `papyrus images apply` | write | Put a candidate picture on a Story as its cover or an inline picture: copy it into the site's media and record where it came from. It never publishes. |
| [`image_story_save`](#image-story-save) | `papyrus images (no command offers it yet)` | write | Save a Story's next version with its text and the pictures it names, uploaded through upload slots, in one step. It never publishes. |
| [`image_discard`](#image-discard) | `papyrus images candidates discard` | write | Reject a picture, or a whole round (which keeps the placeholder). The private file is deleted; the record stays. |

Effect: `read` changes nothing; `write` changes records; `spend` asks an image provider to make something, which costs money and only works when the site's image generation is configured and approved. Every operation needs an editor or admin of the site; readers get none.

## Results and errors

Every call returns one envelope. Success: `{"ok": true, "op", "publication", "result", "warnings"}`. Failure: `{"ok": false, "op", "error": {"code", "message", "retryable", "details"}}`.

The commands print the envelope as JSON and exit 0 on success and 2 on any error. `--dry-run` on a write or spend command checks the input and prints it back as `{"dryRun": true, "input": ...}` in the result without calling anything. `--input-file PATH` gives the whole input as JSON; flags override it. A command is run as an agent unless there is positive evidence of a person: an interactive terminal on standard input, no `PAPYRUS_ACTOR_KIND=agent`, and none of the markers a coding-agent runtime sets (`src/papyrus_content/actor_identity.py`). A script, a CI step, a pipe or an agent's shell is an agent, so an agent that says nothing is still one; an agent may not call person-only operations and gets one picture, not a set.

**Applying a picture.** `apply` requires `--alt`, written by someone who has seen the picture. A generation brief is an instruction to the image model, not a description, so alt text that is empty, equal to the brief or containing it is refused with `checks_failed`, and the Story checklist's `illustration` step stays open for a cover whose alt text is the brief. `apply` never marks a picture `human-verified` on its own: only `--reviewed`, said by a person who looked at the picture, does that (recorded with who and when). An agent passing `--reviewed` is refused with `human_required`; every other apply leaves the picture `unreviewed`, with the site's `imageReview` setting recorded on its row. `images review --decision keep` is the other way, and only a person may.

Every operation may return `invalid_input`, `not_authorized`, `service_unavailable`, `not_implemented`.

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

## image_profile_get

Read the publication's visual style profile, the current version or an older one.

- Command: `papyrus guidelines show --kind image`
- MCP tool: `image_profile_get`
- Effect: read
- Agent may call: from `observe`

Input:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `version` | integer | no | A version number; the current version when left out. |

Result:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `profile` | object | yes | The visual style document: a full or partial profile (design section 5.2). |
| `itemId` | string | yes |  |
| `versionNumber` | integer | yes |  |
| `updatedAt` | string | no |  |
| `updatedBy` | string | no |  |
| `contentHash` | string | yes |  |

Errors: `not_found`.

Example input:

```json
{}
```

Example result:

```json
{
  "profile": {
    "schemaVersion": 1,
    "identity": {
      "summary": "Flat, calm editorial illustration."
    }
  },
  "itemId": "item-editorial-doctrine-visual-style-v3",
  "versionNumber": 3,
  "updatedAt": "2026-11-07T17:51:39Z",
  "updatedBy": "account-1",
  "contentHash": "sha256:0f3a"
}
```

## image_profile_resolve

Show the style that would apply to a Story, section and use, with the layer every field came from.

- Command: `papyrus images style resolve`
- MCP tool: `image_profile_resolve`
- Effect: read
- Agent may call: from `observe`

Input:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `target` | object | no | What the picture is for: a Story or a Reference. |
| `sectionId` | string | no | A section id; worked out from the Story when left out. |
| `use` | string | yes | Where the picture goes: the cover, inline in the body, or a social card. One of: `cover`, `inline`, `social`. |
| `imageType` | string | no | A key from the profile's imageTypes, such as cover-illustration. Omit for a cover or social card to get the publication's default; inside the article you must name one. |

Result:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `resolutionHash` | string | yes |  |
| `profile` | object/null | yes | Which profile version; null when the publication has none. |
| `layers` | array | yes |  |
| `effective` | object | yes |  |
| `fieldSources` | object | yes |  |
| `imageType` | string | yes |  |
| `imageTypeChosenBy` | string | yes | Whether the caller named the image type or the use's default supplied it. One of: `request`, `default-for-use`. |
| `availableTypes` | array | yes |  |
| `constraints` | array | yes |  |
| `warnings` | array | yes |  |

Errors: `constraint_conflict`, `image_type_required`, `image_type_unknown`, `not_found`.

Example input:

```json
{
  "target": {
    "kind": "story",
    "lineageId": "story-containment-note"
  },
  "use": "cover",
  "imageType": "cover-illustration"
}
```

Example result:

```json
{
  "resolutionHash": "sha256:91bc",
  "profile": {
    "itemId": "item-editorial-doctrine-visual-style-v3",
    "versionNumber": 3,
    "contentHash": "sha256:0f3a"
  },
  "layers": [
    {
      "layer": "publication"
    },
    {
      "layer": "use"
    },
    {
      "layer": "image-type"
    }
  ],
  "effective": {
    "aspectRatio": "16:9"
  },
  "fieldSources": {
    "aspectRatio": "use:cover"
  },
  "imageType": "cover-illustration",
  "imageTypeChosenBy": "request",
  "availableTypes": [
    {
      "key": "cover-illustration",
      "label": "Cover illustration",
      "description": "A calm editorial illustration for the cover.",
      "sources": [
        "generated",
        "stock"
      ]
    }
  ],
  "constraints": [],
  "warnings": []
}
```

## image_profile_diff

Show what saving a style document would change, without saving it.

- Command: `papyrus guidelines versions diff --kind image`
- MCP tool: `image_profile_diff`
- Effect: read
- Agent may call: from `observe`

Input:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `document` | object | yes | The visual style document: a full or partial profile (design section 5.2). |

Result:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `changes` | array | yes |  |
| `constraintChanges` | array | yes |  |
| `wouldCreateVersion` | integer | yes |  |

Errors: `constraint_conflict`.

Example input:

```json
{
  "document": {
    "identity": {
      "mood": [
        "calm"
      ]
    }
  }
}
```

Example result:

```json
{
  "changes": [
    {
      "path": "identity.mood",
      "from": [
        "calm",
        "precise"
      ],
      "to": [
        "calm"
      ]
    }
  ],
  "constraintChanges": [],
  "wouldCreateVersion": 4
}
```

## image_profile_save

Save a style document as a new profile version.

- Command: `papyrus guidelines save-revision --kind image`
- MCP tool: `image_profile_save`
- Effect: write
- Agent may call: from `prepare`
- Note: Adding, changing or removing a binding constraint needs an admin, a person or an agent in that admin's session. The document is laid over the current profile (objects merge, lists replace, null removes a key). For the very first profile pass none as expectedCurrentVersionId. Saving a document that changes nothing makes no version.

Input:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `document` | object | yes | The visual style document: a full or partial profile (design section 5.2). |
| `reason` | string | yes | Why, in plain words. It is recorded with who and when. |
| `expectedCurrentVersionId` | string | yes | The profile's current version id when you read it. |
| `onInstructionOf` | string | no | For an agent only: the admin it acts for. In that admin's own signed-in session it is that admin; on the operator lane (--auth iam) it is the person who asked. |
| `quote` | string | no | For an agent only: that person's own words, recorded with the version. |
| `agent` | string | no | For an agent only: its name, recorded as the one who saved the version. Left out, the declared provenance names it. |

Result:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `itemId` | string | yes |  |
| `versionNumber` | integer | yes |  |
| `contentHash` | string | yes |  |

Errors: `human_required`, `stale_version`, `constraint_conflict`.

Example input:

```json
{
  "document": {
    "identity": {
      "mood": [
        "calm"
      ]
    }
  },
  "reason": "Dropped one mood word.",
  "expectedCurrentVersionId": "item-editorial-doctrine-visual-style-v3"
}
```

Example result:

```json
{
  "itemId": "item-editorial-doctrine-visual-style-v4",
  "versionNumber": 4,
  "contentHash": "sha256:7d21"
}
```

## image_profile_history

List the profile's versions, newest first, with who changed it and why.

- Command: `papyrus guidelines versions list --kind image`
- MCP tool: `image_profile_history`
- Effect: read
- Agent may call: from `observe`

Input:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `limit` | integer | no | How many versions to return. |
| `nextToken` | string | no | Pass this to get the next page. Absent when there is no more. |

Result:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `versions` | array | yes |  |
| `nextToken` | string | no | Pass this to get the next page. Absent when there is no more. |

Errors: only the common ones.

Example input:

```json
{
  "limit": 2
}
```

Example result:

```json
{
  "versions": [
    {
      "versionNumber": 3,
      "at": "2026-11-07T17:51:39Z",
      "by": "account-1",
      "byKind": "human",
      "reason": "First profile.",
      "contentHash": "sha256:0f3a"
    }
  ]
}
```

## image_profile_init

Draft a starting style document from the site's brand, for an editor to correct and save. Saves nothing.

- Command: `papyrus images style create`
- MCP tool: `image_profile_init`
- Effect: read
- Agent may call: from `observe`
- Note: The draft holds the shape of a profile and the colours the brand names, and no style wording: an editor writes that. Nothing is saved; save the draft with image_profile_save after correcting it.

Input:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `brand` | object | no | What the site's brand files say. Everything in it is optional. |

Result:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `document` | object | yes | The visual style document: a full or partial profile (design section 5.2). |
| `expectedCurrentVersionId` | string | yes | Pass this to image_profile_save when saving the draft. |
| `notes` | array | yes | What an editor still has to write. |
| `profileExists` | boolean | yes |  |

Errors: only the common ones.

Example input:

```json
{
  "brand": {
    "name": "Example Daily",
    "palette": [
      {
        "name": "Ink blue",
        "hex": "#1f2a44",
        "token": "brand"
      }
    ]
  }
}
```

Example result:

```json
{
  "document": {
    "schemaVersion": 2,
    "identity": {
      "palette": [
        {
          "name": "Ink blue",
          "hex": "#1f2a44",
          "token": "brand"
        }
      ]
    }
  },
  "expectedCurrentVersionId": "none",
  "notes": [
    "Write identity.summary and identity.masterPrompt."
  ],
  "profileExists": false
}
```

## image_profile_example_add

Add an example or an avoid-this picture to the profile, as a new version.

- Command: `papyrus images examples create`
- MCP tool: `image_profile_example_add`
- Effect: write
- Agent may call: from `prepare`
- Note: From the command line, --file PICTURE uploads the picture first (the same three steps the newsroom takes) and fills in attachmentId. sendToProvider is allowed to whoever may save the profile, because the service cannot tell whether a picture shows identifiable people or logos. An example belongs to one image type; a child type does not inherit its parent's examples.

Input:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `attachmentId` | string | yes | The id of a picture already uploaded through the newsroom's upload step (PNG, JPEG or WebP, at most 10 MB). |
| `kind` | string | yes | One of: `exemplar`, `negative`. |
| `note` | string | yes | Why this picture is a good example, or what to avoid. |
| `imageType` | string | yes | The image type this example belongs to, or identity for a brand-wide example. |
| `sendToProvider` | boolean | no | Send it to the image model as a style reference. Default false. |
| `reason` | string | yes | Why, in plain words. It is recorded with who and when. |
| `expectedCurrentVersionId` | string | yes | The profile's current version id when you read it. |

Result:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `attachmentId` | string | yes |  |
| `sha256` | string | yes |  |
| `versionNumber` | integer | yes |  |
| `imageType` | string | no |  |

Errors: `human_required`, `image_type_unknown`, `not_found`, `stale_version`.

Example input:

```json
{
  "attachmentId": "model-attachment-1",
  "imageType": "cover-illustration",
  "kind": "exemplar",
  "note": "The calm we want.",
  "reason": "Cover from the containment Story.",
  "expectedCurrentVersionId": "item-editorial-doctrine-visual-style-v3"
}
```

Example result:

```json
{
  "attachmentId": "model-attachment-1",
  "sha256": "sha256:aa10",
  "versionNumber": 4,
  "imageType": "cover-illustration"
}
```

## image_profile_example_remove

Remove an example picture from the profile, as a new version.

- Command: `papyrus images examples delete`
- MCP tool: `image_profile_example_remove`
- Effect: write
- Agent may call: from `prepare`
- Note: The file stays for older profile versions, so a picture made from an older version keeps the examples it was made with.

Input:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `attachmentId` | string | yes |  |
| `imageType` | string | no | Remove it from this image type only (or identity). Left out, it is removed from every list that has it. |
| `reason` | string | yes | Why, in plain words. It is recorded with who and when. |
| `expectedCurrentVersionId` | string | yes | The profile's current version id when you read it. |

Result:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `versionNumber` | integer | yes |  |
| `removedFrom` | array | no | The image types (or identity) it was removed from. |

Errors: `not_found`, `stale_version`.

Example input:

```json
{
  "attachmentId": "model-attachment-1",
  "reason": "Too photographic.",
  "expectedCurrentVersionId": "item-editorial-doctrine-visual-style-v4"
}
```

Example result:

```json
{
  "versionNumber": 5,
  "removedFrom": [
    "cover-illustration"
  ]
}
```

## image_capabilities

Say which image models this site can use and whether spending is approved.

- Command: `papyrus images capabilities show`
- MCP tool: `image_capabilities`
- Effect: read
- Agent may call: from `observe`

Input:

None.

Result:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `configured` | boolean | yes |  |
| `models` | array | yes |  |
| `approvedForSpend` | boolean | yes |  |
| `unreviewedMayPublish` | boolean | no |  |
| `spendCeilings` | object | no |  |
| `spentTodayUsd` | number | no |  |

Errors: only the common ones.

Example input:

```json
{}
```

Example result:

```json
{
  "configured": false,
  "models": [],
  "approvedForSpend": false
}
```

## image_brief_draft

Work out a starting brief and stock search from a Story's title and deck.

- Command: `papyrus images (no command offers it yet)`
- MCP tool: `image_brief_draft`
- Effect: read
- Agent may call: from `observe`

Input:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `target` | object | yes | What the picture is for: a Story or a Reference. |
| `use` | string | yes | Where the picture goes: the cover, inline in the body, or a social card. One of: `cover`, `inline`, `social`. |
| `imageType` | string | no | A key from the profile's imageTypes, such as cover-illustration. Omit for a cover or social card to get the publication's default; inside the article you must name one. |

Result:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `brief` | string | yes |  |
| `searchTarget` | string | yes |  |
| `imageType` | string | no |  |
| `imageTypeChosenBy` | string | no | Whether the caller named the image type or the use's default supplied it. One of: `request`, `default-for-use`. |
| `typeChoices` | array | no |  |
| `derivedFrom` | array | yes |  |
| `workedOut` | boolean | yes |  |

Errors: `image_type_required`, `not_found`.

Example input:

```json
{
  "target": {
    "kind": "story",
    "lineageId": "story-containment-note"
  },
  "use": "cover",
  "imageType": "cover-illustration"
}
```

Example result:

```json
{
  "brief": "A locked filing cabinet with one drawer ajar",
  "searchTarget": "filing cabinet",
  "imageType": "cover-illustration",
  "imageTypeChosenBy": "request",
  "typeChoices": [
    {
      "key": "cover-illustration",
      "label": "Cover illustration",
      "description": "A calm editorial illustration for the cover.",
      "sources": [
        "generated",
        "stock"
      ]
    }
  ],
  "derivedFrom": [
    "title",
    "deck"
  ],
  "workedOut": true
}
```

## image_prompt_preview

Show exactly what would be asked of the image model, and what it would cost, without making anything.

- Command: `papyrus images prompt preview`
- MCP tool: `image_prompt_preview`
- Effect: read
- Agent may call: from `observe`

Input:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `target` | object | no | What the picture is for: a Story or a Reference. |
| `sectionId` | string | no | A section id; worked out from the Story when left out. With no target it is the only place the section layer comes from. |
| `use` | string | yes | Where the picture goes: the cover, inline in the body, or a social card. One of: `cover`, `inline`, `social`. |
| `imageType` | string | no | A key from the profile's imageTypes, such as cover-illustration. Omit for a cover or social card to get the publication's default; inside the article you must name one. |
| `brief` | string | yes | What the picture should show. The publication's style rules are added by the service, never written here. |
| `count` | integer | no | How many to make (default 1). More than 1 is for a person choosing; an agent asking for more gets set_needs_person. |
| `spread` | string | no | Four takes of one image type, or one take of each type the use allows that can be generated. One of: `variations`, `types`. |
| `imageTypes` | array | no | Image types to spread across, from the profile. |
| `model` | string | no | A configured, approved model. Recorded as requested and never swapped. |
| `acceptFallback` | string | no | Id of a fallback offered in a capability_unsupported error, to use instead. |
| `references` | array | no | Example ids of the chosen image type to send as style references. Nothing else is accepted. |
| `speed` | string | no | Which lane: auto picks by who is asking (a person standard, an agent batch at half price). One of: `auto`, `standard`, `batch`. |

Result:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `plans` | array | yes |  |
| `estimate` | object | yes | What it would cost; spends nothing. |
| `capabilityCheck` | object | yes |  |

Errors: `capability_unsupported`, `constraint_conflict`, `generation_not_configured`, `image_type_required`, `image_type_unknown`, `not_found`, `set_needs_person`, `source_not_allowed`.

Example input:

```json
{
  "target": {
    "kind": "story",
    "lineageId": "story-containment-note"
  },
  "use": "cover",
  "imageType": "cover-illustration",
  "brief": "A locked filing cabinet with one drawer ajar"
}
```

Example result:

```json
{
  "plans": [
    {
      "planVersion": "image-prompt/v2",
      "imageType": "cover-illustration",
      "segments": [],
      "avoid": []
    }
  ],
  "estimate": {
    "priced": false
  },
  "capabilityCheck": {
    "ok": true
  }
}
```

## image_search

Find stock pictures for a Story, four at a time.

- Command: `papyrus images (no command offers it yet)`
- MCP tool: `image_search`
- Effect: read
- Agent may call: from `observe`
- Note: Nothing is stored until a picture is selected or applied.

Input:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `target` | object | yes | What the picture is for: a Story or a Reference. |
| `use` | string | no | Where the picture goes: the cover, inline in the body, or a social card. One of: `cover`, `inline`, `social`. |
| `imageType` | string | no | A key from the profile's imageTypes, such as cover-illustration. Omit for a cover or social card to get the publication's default; inside the article you must name one. |
| `query` | string | no | Search words; worked out from the Story when left out. |
| `source` | string | no | A stock source, for example wikimedia-commons. |
| `cursor` | string | no | The nextCursor of the previous page. |
| `exclude` | array | no | Candidate ids already shown, which never come back. |

Result:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `imageType` | string | no |  |
| `imageTypeChosenBy` | string | no | Whether the caller named the image type or the use's default supplied it. One of: `request`, `default-for-use`. |
| `candidates` | array | yes |  |
| `nextCursor` | string/null | yes |  |
| `searched` | string | yes |  |
| `searchedFromStory` | boolean | yes |  |

Errors: `image_type_required`, `image_type_unknown`, `not_found`, `source_not_allowed`.

Example input:

```json
{
  "target": {
    "kind": "story",
    "lineageId": "story-containment-note"
  },
  "use": "cover",
  "imageType": "cover-illustration"
}
```

Example result:

```json
{
  "imageType": "cover-illustration",
  "imageTypeChosenBy": "request",
  "candidates": [],
  "nextCursor": null,
  "searched": "filing cabinet",
  "searchedFromStory": true
}
```

## image_generate

Make pictures from a brief in the publication's style. The pictures arrive later.

- Command: `papyrus images generate`
- MCP tool: `image_generate`
- Effect: spend
- Agent may call: from `draft`
- Note: Spends only when the site's image generation is configured and approved. Every refusal (no model, spending not approved, a ceiling, the style's rules) is answered before anything is made. Over the connector the round is recorded with its pictures running and made by the site's background runner; read it with image_round_get until done. A round that cannot be made ends failed with a reason, never running.

Input:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `target` | object | no | What the picture is for: a Story or a Reference. |
| `sectionId` | string | no | A section id; worked out from the Story when left out. With no target it is the only place the section layer comes from. |
| `use` | string | yes | Where the picture goes: the cover, inline in the body, or a social card. One of: `cover`, `inline`, `social`. |
| `imageType` | string | no | A key from the profile's imageTypes, such as cover-illustration. Omit for a cover or social card to get the publication's default; inside the article you must name one. |
| `brief` | string | yes | What the picture should show. The publication's style rules are added by the service, never written here. |
| `count` | integer | no | How many to make (default 1). More than 1 is for a person choosing; an agent asking for more gets set_needs_person. |
| `spread` | string | no | Four takes of one image type, or one take of each type the use allows that can be generated. One of: `variations`, `types`. |
| `imageTypes` | array | no | Image types to spread across, from the profile. |
| `model` | string | no | A configured, approved model. Recorded as requested and never swapped. |
| `acceptFallback` | string | no | Id of a fallback offered in a capability_unsupported error, to use instead. |
| `references` | array | no | Example ids of the chosen image type to send as style references. Nothing else is accepted. |
| `speed` | string | no | Which lane: auto picks by who is asking (a person standard, an agent batch at half price). One of: `auto`, `standard`, `batch`. |
| `requestId` | string | no | Your own id for this request. Asking again with the same id gives the first round back and makes and charges nothing more; use a new id to make new pictures. |

Result:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `roundId` | string | yes |  |
| `imageType` | string | no |  |
| `imageTypeChosenBy` | string | no | Whether the caller named the image type or the use's default supplied it. One of: `request`, `default-for-use`. |
| `candidates` | array | yes |  |
| `estimate` | object | no | What it would cost; spends nothing. |

Errors: `capability_unsupported`, `constraint_conflict`, `generation_not_configured`, `image_type_required`, `image_type_unknown`, `not_found`, `provider_busy`, `set_needs_person`, `source_not_allowed`, `spend_ceiling_exceeded`.

Example input:

```json
{
  "target": {
    "kind": "story",
    "lineageId": "story-containment-note"
  },
  "use": "cover",
  "imageType": "cover-illustration",
  "brief": "A locked filing cabinet with one drawer ajar"
}
```

Example result:

```json
{
  "roundId": "round-1",
  "imageType": "cover-illustration",
  "imageTypeChosenBy": "request",
  "candidates": [
    {
      "id": "candidate-1",
      "position": 0,
      "status": "running",
      "imageType": "cover-illustration",
      "origin": "generated",
      "lane": "standard"
    }
  ],
  "estimate": {
    "priced": false
  }
}
```

## image_figure_add

Record a figure drawn with the publication's figure system as a picture to preview, review and apply. It draws and generates nothing.

- Command: `papyrus images candidates create --figure PATH`
- MCP tool: `image_figure_add`
- Effect: write
- Agent may call: from `draft`
- Note: Needs an image type whose sources include figure-system. The figure is drawn and rendered elsewhere; this only records it. The pictures are brought in the way image_candidate_add brings one in (an upload slot each, then the same checks on the stored bytes); a figure is ours, so it carries no credit. On the command line it is `papyrus images candidates create --figure figure.json` with --file and --dark-file (or --upload and --dark-upload); figure.json holds the acceptance fields.

Input:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `target` | object | yes | What the picture is for: a Story or a Reference. |
| `imageType` | string | yes | The image type the figure is for, such as cover-diagram. It must allow the figure-system source. |
| `uploadIds` | object | no | Pictures already uploaded through the newsroom's upload step. |
| `figureId` | string | no | The id of the figure record, once the backend stores figures (PPY-cd4585). |
| `figure` | object | yes | The figure.json acceptance fields. |

Give exactly one of: `uploadIds`, `figureId`.

Result:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `candidateId` | string | yes |  |
| `origin` | string | yes | One of: `figure`. |
| `checks` | array | yes |  |

Errors: `checks_failed`, `image_type_unknown`, `not_found`, `source_not_allowed`.

Example input:

```json
{
  "target": {
    "kind": "story",
    "lineageId": "story-containment-note"
  },
  "imageType": "cover-diagram",
  "uploadIds": {
    "light": "upload-2",
    "dark": "upload-3"
  },
  "figure": {
    "audience": "Editors deciding what to publish.",
    "shows": "Which checks run before a picture is applied.",
    "complements": "The paragraph on review."
  }
}
```

Example result:

```json
{
  "candidateId": "candidate-7",
  "origin": "figure",
  "checks": [
    {
      "name": "alt-text",
      "passed": true
    }
  ]
}
```

## image_upload_create

Ask for an upload address for one picture of a Story or Reference. Put the bytes there, then add the candidate. Nothing is stored yet.

- Command: `papyrus images uploads create`
- MCP tool: `image_upload_create`
- Effect: write
- Agent may call: from `draft`
- Note: The address is private storage, never the site's media: the file is stored under a key built from the Story and the SHA-256, signed for this type and length. The hosted tools never take a file path, so an agent puts the bytes to the address itself. On the command line, `images candidates create --file` does all of it. A slot nobody uses expires a day after it was issued: its catalog row is removed and its upload id is refused from then on.

Input:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `target` | object | yes | What the picture is for: a Story or a Reference. |
| `filename` | string | yes | The file's own name, such as cover.png. It is kept with the candidate as the picture's original name. |
| `mediaType` | string | yes | The picture's type: image/png, image/jpeg, image/gif, image/webp, image/avif or image/svg+xml. The stored bytes must be this type. |
| `byteSize` | integer | yes | The file's length in bytes. The address is good for exactly this many. |
| `sha256` | string | yes | The file's SHA-256, 64 hexadecimal digits. It names the stored file, so the same picture is kept once. |
| `imageType` | string | no | The image type the picture will be filed under, from the profile's imageTypes. Given, it is checked before any address is issued, so a wrong one takes no slot. |
| `forFigure` | boolean | no | The picture is a drawn figure: the image type must take figures drawn with the figure system. Checked with imageType, before any address is issued. |

Result:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `uploadId` | string | yes | Pass this to image_candidate_add once the bytes are stored. |
| `uploadUrl` | string | yes | PUT the file here. |
| `requiredHeaders` | object | yes | Send these headers with the PUT, as they are. |
| `expiresAt` | string | yes | The address stops working then, ten minutes after it was issued. |

Errors: `image_type_unknown`, `not_found`, `source_not_allowed`.

Example input:

```json
{
  "target": {
    "kind": "story",
    "lineageId": "story-containment-note"
  },
  "filename": "cover.png",
  "mediaType": "image/png",
  "byteSize": 2097152,
  "sha256": "0f3a0f3a0f3a0f3a0f3a0f3a0f3a0f3a0f3a0f3a0f3a0f3a0f3a0f3a0f3a0f3a",
  "imageType": "cover-illustration"
}
```

Example result:

```json
{
  "uploadId": "picture-upload-eyJieXRlU2l6ZSI6MjA5NzE1Mn0",
  "uploadUrl": "https://example.invalid/upload/cover.png",
  "requiredHeaders": {
    "content-type": "image/png",
    "content-length": "2097152"
  },
  "expiresAt": "2026-12-11T18:10:00.000Z"
}
```

## image_candidate_add

Bring a picture in as a candidate for a Story or Reference, with its dark twin and its credit. Put the bytes to an upload address first.

- Command: `papyrus images candidates create`
- MCP tool: `image_candidate_add`
- Effect: write
- Agent may call: from `draft`
- Note: Completes the upload and judges the stored bytes, not what the caller said: the type is read from the first bytes (PNG, JPEG, GIF, WebP, AVIF or SVG), the picture must decode and be within the size and pixel limits, and a dark twin must have the light picture's shape. A file that fails is deleted and nothing is recorded; the same picture brought in twice is one file and one candidate, and what is said the second time about whose it is (ours, credit, licence, source) replaces what was said the first. The candidate records who added it, through what (cli or mcp), which agent, when, the SHA-256, the source address, the credit and licence, and whether it is ours. On the command line only, --file and --dark-file take the pictures from this machine and do the upload address, the PUT and this call in one command; --figure PATH records a drawn figure (image_figure_add) instead. With url (and darkUrl) the server fetches the address itself, in the image function, through the one safe fetch (https only, public addresses only, every redirect checked, the size limit, no SVG, the type read from the bytes), and the candidate has origin url with the address as its source; it always needs a credit. --dry-run says what would be fetched and where the candidate would go, and fetches nothing.

Input:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `target` | object | yes | What the picture is for: a Story or a Reference. |
| `imageType` | string | yes | A key from the profile's imageTypes, such as cover-illustration. The picture is filed under it. |
| `upload` | string | no | The uploadId of the picture, from image_upload_create, after its bytes were put to the address. Give this or url. |
| `darkUpload` | string | no | The uploadId of the picture's dark twin, the same picture for dark mode. Its shape must match the light picture's within 0.5%. |
| `url` | string | no | The https address of the picture, which the server fetches itself. Give this or upload. It needs a credit, and the address is recorded as the source. SVG is refused from an address. |
| `darkUrl` | string | no | The https address of the picture's dark twin, fetched the same way. Goes with url. |
| `credit` | string | no | Who made the picture. Needed unless it is ours; always needed for a picture from an address. |
| `licence` | string | no | The licence it may be used under. |
| `sourceUrl` | string | no | Where the picture came from. Not for a picture from an address: that address is the source. |
| `ours` | boolean | no | The picture is ours (made by us or paid for), so it needs no credit. Not for a picture from an address. |

Give exactly one of: `upload`, `url`.

Result:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `candidateId` | string | yes |  |
| `roundId` | string | yes |  |
| `origin` | string | yes | One of: `upload`, `url`. |
| `imageType` | string | yes |  |
| `width` | integer | yes |  |
| `height` | integer | yes |  |
| `darkTwin` | boolean | yes | Whether the candidate has a dark twin. |
| `checks` | array | yes |  |

Errors: `image_type_unknown`, `not_found`.

Example input:

```json
{
  "target": {
    "kind": "story",
    "lineageId": "story-containment-note"
  },
  "imageType": "cover-illustration",
  "upload": "picture-upload-eyJieXRlU2l6ZSI6MjA5NzE1Mn0",
  "ours": true
}
```

Example result:

```json
{
  "candidateId": "candidate-upload-1a2b3c4d5e6f",
  "roundId": "round-upload-1a2b3c4d5e6f",
  "origin": "upload",
  "imageType": "cover-illustration",
  "width": 1920,
  "height": 1088,
  "darkTwin": false,
  "checks": [
    {
      "name": "format",
      "passed": true
    },
    {
      "name": "decodes",
      "passed": true
    },
    {
      "name": "size",
      "passed": true
    }
  ]
}
```

Example input:

```json
{
  "target": {
    "kind": "story",
    "lineageId": "story-containment-note"
  },
  "imageType": "cover-photo",
  "url": "https://images.example/a.jpg",
  "credit": "Photo: A. Person"
}
```

Example result:

```json
{
  "candidateId": "candidate-url-9f8e7d6c5b4a",
  "roundId": "round-url-9f8e7d6c5b4a",
  "origin": "url",
  "imageType": "cover-photo",
  "width": 1920,
  "height": 1088,
  "darkTwin": false,
  "checks": [
    {
      "name": "format",
      "passed": true
    },
    {
      "name": "decodes",
      "passed": true
    },
    {
      "name": "size",
      "passed": true
    }
  ]
}
```

## image_round_get

Read a round of pictures and say whether they are all done.

- Command: `papyrus images candidates list`
- MCP tool: `image_round_get`
- Effect: read
- Agent may call: from `observe`

Input:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `roundId` | string | yes |  |

Result:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `roundId` | string | yes |  |
| `target` | object | no | What the picture is for: a Story or a Reference. |
| `use` | string | yes | Where the picture goes: the cover, inline in the body, or a social card. One of: `cover`, `inline`, `social`. |
| `imageType` | string | no |  |
| `brief` | string | no |  |
| `candidates` | array | yes |  |
| `done` | boolean | yes |  |

Errors: `not_found`.

Example input:

```json
{
  "roundId": "round-1"
}
```

Example result:

```json
{
  "roundId": "round-1",
  "target": {
    "kind": "story",
    "lineageId": "story-containment-note"
  },
  "use": "cover",
  "imageType": "cover-illustration",
  "brief": "A locked filing cabinet with one drawer ajar",
  "candidates": [
    {
      "id": "candidate-1",
      "position": 0,
      "status": "ready",
      "treatment": "editorial-illustration",
      "imageType": "cover-illustration",
      "origin": "generated",
      "lane": "standard",
      "reviewStatus": "unreviewed"
    }
  ],
  "done": true
}
```

## image_candidate_get

Read one picture's full record, with a short-lived preview address.

- Command: `papyrus images candidates show`
- MCP tool: `image_candidate_get`
- Effect: read
- Agent may call: from `observe`

Input:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `candidateId` | string | yes |  |

Result:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `candidate` | object | yes | The full ImageCandidate record. |
| `previewUrl` | string | no |  |

Errors: `not_found`.

Example input:

```json
{
  "candidateId": "candidate-1"
}
```

Example result:

```json
{
  "candidate": {
    "id": "candidate-1",
    "position": 0,
    "status": "ready",
    "treatment": "editorial-illustration",
    "imageType": "cover-illustration",
    "origin": "generated",
    "lane": "standard",
    "reviewStatus": "unreviewed"
  },
  "previewUrl": "https://example.invalid/preview/candidate-1"
}
```

## image_list

List the rounds and pictures made for a Story or Reference, newest first.

- Command: `papyrus images (no command offers it yet)`
- MCP tool: `image_list`
- Effect: read
- Agent may call: from `observe`

Input:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `target` | object | yes | What the picture is for: a Story or a Reference. |
| `status` | string | no | One of: `queued`, `pending`, `running`, `ready`, `failed`, `rejected`, `applied`, `unapplied`, `expired`. |
| `nextToken` | string | no | Pass this to get the next page. Absent when there is no more. |

Result:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `rounds` | array | yes |  |
| `nextToken` | string | no | Pass this to get the next page. Absent when there is no more. |

Errors: `not_found`.

Example input:

```json
{
  "target": {
    "kind": "story",
    "lineageId": "story-containment-note"
  }
}
```

Example result:

```json
{
  "rounds": [
    {
      "roundId": "round-1",
      "use": "cover",
      "imageType": "cover-illustration",
      "brief": "A locked filing cabinet",
      "createdAt": "2026-11-07T18:00:00Z",
      "candidates": [
        {
          "id": "candidate-1",
          "position": 0,
          "status": "ready",
          "treatment": "editorial-illustration",
          "imageType": "cover-illustration",
          "origin": "generated",
          "lane": "standard",
          "reviewStatus": "unreviewed"
        }
      ]
    }
  ]
}
```

## image_retry

Make a new picture to replace one that failed. The ones that worked stay.

- Command: `papyrus images (no command offers it yet)`
- MCP tool: `image_retry`
- Effect: spend
- Agent may call: from `draft`
- Note: The design lists only candidateId; speed is added because it says a retry can choose standard (section 7.4).

Input:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `candidateId` | string | yes | A failed picture. |
| `speed` | string | no | Lane for the new picture; a batch failure retries as batch by default. One of: `auto`, `standard`, `batch`. |

Result:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `roundId` | string | yes |  |
| `candidate` | object | yes |  |
| `estimate` | object | no | What it would cost; spends nothing. |

Errors: `candidate_closed`, `candidate_not_ready`, `capability_unsupported`, `generation_not_configured`, `not_found`, `provider_busy`.

Example input:

```json
{
  "candidateId": "candidate-3"
}
```

Example result:

```json
{
  "roundId": "round-1",
  "candidate": {
    "id": "candidate-5",
    "position": 4,
    "status": "queued",
    "retryOf": "candidate-3"
  },
  "estimate": {
    "priced": false
  }
}
```

## image_iterate

Make new pictures from one you have, with an instruction such as 'less busy'.

- Command: `papyrus images (no command offers it yet)`
- MCP tool: `image_iterate`
- Effect: spend
- Agent may call: from `draft`
- Note: The profile and its rules are resolved again and put back into the request; an instruction cannot remove them.

Input:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `candidateId` | string | yes |  |
| `instruction` | string | yes | What to change, in plain words. |
| `count` | integer | no | How many to make (default 1). More than 1 is for a person choosing. |
| `useAsReference` | boolean | no | Send the picture to the model as a reference. Default true when the model can edit. |

Result:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `roundId` | string | yes |  |
| `imageType` | string | no |  |
| `imageTypeChosenBy` | string | no | Whether the caller named the image type or the use's default supplied it. One of: `request`, `default-for-use`. |
| `candidates` | array | yes |  |
| `estimate` | object | no | What it would cost; spends nothing. |

Errors: `candidate_closed`, `candidate_not_ready`, `capability_unsupported`, `constraint_conflict`, `generation_not_configured`, `not_found`, `provider_busy`, `set_needs_person`.

Example input:

```json
{
  "candidateId": "candidate-1",
  "instruction": "less busy, subject lower"
}
```

Example result:

```json
{
  "roundId": "round-2",
  "candidates": [
    {
      "id": "candidate-6",
      "position": 0,
      "status": "queued",
      "lane": "batch"
    }
  ],
  "estimate": {
    "priced": false
  }
}
```

## image_select

Record a picture as the pick. It changes no Story and is not approval.

- Command: `papyrus images candidates select`
- MCP tool: `image_select`
- Effect: write
- Agent may call: from `draft`

Input:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `candidateId` | string | no |  |
| `candidateRef` | string | no | A stock picture's reference from image_search. |
| `reason` | string | yes | Why, in plain words. It is recorded with who and when. |

Give exactly one of: `candidateId`, `candidateRef`.

Result:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `candidateId` | string | yes |  |
| `selection` | object | yes |  |

Errors: `candidate_closed`, `candidate_not_ready`, `not_found`.

Example input:

```json
{
  "candidateId": "candidate-1",
  "reason": "Calmest of the four."
}
```

Example result:

```json
{
  "candidateId": "candidate-1",
  "selection": {
    "by": "account-1",
    "byKind": "agent",
    "at": "2026-11-07T18:05:00Z",
    "reason": "Calmest of the four."
  }
}
```

## image_unapply

Undo an applied picture: the Story gets a newer version with the cover it replaced, or no cover, or the inline picture taken out.

- Command: `papyrus images unapply`
- MCP tool: `image_unapply`
- Effect: write
- Agent may call: from `draft`
- Note: Runs in the image function, like apply. A cover goes back to the picture, alt text and credit it replaced (the apply recorded them on its row); a cover that replaced nothing leaves the Story with no cover; an inline picture's line is taken out. The files and the picture's rows stay with the earlier versions. It never publishes. Any editor or agent may unapply.

Input:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `target` | object | yes | What the picture is for: a Story or a Reference. |
| `mediaAssetId` | string | yes | The id of the applied picture's MediaAsset row, from the apply answer. |
| `expectedCurrentVersionId` | string | yes | The Story's current version id when you read it. The write is refused with stale_version if the Story has moved on. |
| `reason` | string | yes | Why, in plain words. It is recorded with who and when. |

Result:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `mediaAssetId` | string | yes |  |
| `restored` | string | yes | One of: `previous-cover`, `placeholder`, `inline-removed`. |
| `savedVersion` | object | yes |  |

Errors: `not_found`, `stale_version`.

Example input:

```json
{
  "target": {
    "kind": "story",
    "lineageId": "story-containment-note"
  },
  "mediaAssetId": "media-asset-1",
  "expectedCurrentVersionId": "item-story-containment-note-v7",
  "reason": "Looks like a photograph."
}
```

Example result:

```json
{
  "mediaAssetId": "media-asset-1",
  "restored": "previous-cover",
  "savedVersion": {
    "versionId": "item-story-containment-note-v9",
    "versionNumber": 9
  }
}
```

## image_review

Keep or remove a picture that was added without a person looking at it.

- Command: `papyrus images (no command offers it yet)`
- MCP tool: `image_review`
- Effect: write
- Agent may call: no (human_required)
- Note: Keep marks the picture human-verified with who and when. Remove runs image_unapply. Either answers the linked review request.

Input:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `mediaAssetId` | string | yes |  |
| `decision` | string | yes | One of: `keep`, `remove`. |
| `note` | string | no |  |
| `expectedCurrentVersionId` | string | no | Needed to remove: the Story's current version id when you read it. |

Result:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `mediaAssetId` | string | yes |  |
| `decision` | string | yes | One of: `keep`, `remove`. |
| `reviewStatus` | string | yes | One of: `unreviewed`, `human-verified`. |
| `savedVersion` | object | no |  |

Errors: `human_required`, `not_found`, `stale_version`.

Example input:

```json
{
  "mediaAssetId": "media-asset-1",
  "decision": "keep"
}
```

Example result:

```json
{
  "mediaAssetId": "media-asset-1",
  "decision": "keep",
  "reviewStatus": "human-verified"
}
```

## image_review_queue

List the pictures that were added without a person, oldest first.

- Command: `papyrus images (no command offers it yet)`
- MCP tool: `image_review_queue`
- Effect: read
- Agent may call: from `observe`

Input:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `nextToken` | string | no | Pass this to get the next page. Absent when there is no more. |

Result:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `items` | array | yes |  |
| `nextToken` | string | no | Pass this to get the next page. Absent when there is no more. |

Errors: only the common ones.

Example input:

```json
{}
```

Example result:

```json
{
  "items": [
    {
      "mediaAssetId": "media-asset-1",
      "target": {
        "kind": "story",
        "lineageId": "story-containment-note"
      },
      "candidateId": "candidate-1",
      "appliedAt": "2026-11-07T18:10:00Z",
      "appliedBy": "account-1",
      "reviewRequestId": "review-1"
    }
  ]
}
```

## image_apply

Put a candidate picture on a Story as its cover or an inline picture: copy it into the site's media and record where it came from. It never publishes.

- Command: `papyrus images apply`
- MCP tool: `image_apply`
- Effect: write
- Agent may call: from `draft`
- Note: Runs in the image function with the site's own rights for every caller, so the person needs only their sign-in. The candidate's file, and its dark twin, are copied to media/assets/<story slug>/ (numbered -2, -3 when the name holds other content, never overwritten; the same content keeps its path) and the Story's next draft version is saved with the picture's MediaAsset rows in one conditional step: a stale --version-id changes nothing. A cover sets front matter image, imageDark, imageAlt and coverImage; an inline picture adds an ::image line at the end of the first section, or below --after-heading, or after paragraph --after-paragraph. A third-party picture is applied with its credit, our own figure with none; a site that requires dark figures refuses a figure with no dark twin. Alt text is required and must describe the picture: never copy the brief, which is an instruction to the model. A picture is human-verified only when a person passes reviewed (recorded with who and when). Every other apply, an agent's always, leaves it unreviewed and records the site's imageReview setting on the picture's row. If the copy succeeds and the save is refused, the copied file stays: it is named by its content, a retry reuses it and no row points at it.

Input:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `candidateId` | string | no |  |
| `candidateRef` | string | no | A stock picture's reference from image_search. |
| `target` | object | yes | What the picture is for: a Story or a Reference. |
| `use` | string | yes | Where the picture goes: the cover, inline in the body, or a social card. One of: `cover`, `inline`, `social`. |
| `imageType` | string | no | A key from the profile's imageTypes, such as cover-illustration. Omit for a cover or social card to get the publication's default; inside the article you must name one. |
| `alt` | string | yes | Alt text written by someone who has seen the picture. Required: it describes what the picture shows, and is refused when empty or when it equals or contains the generation brief. |
| `reviewed` | boolean | no | Someone says they looked at the picture. Without it the picture stays unreviewed. |
| `caption` | string | no |  |
| `afterHeading` | string | no | An inline picture only: put it right below the heading with this text (case does not matter). Without this and afterParagraph it goes at the end of the first section. |
| `afterParagraph` | integer | no | An inline picture only: put it after this paragraph of the text, counting prose paragraphs from 1. Not with afterHeading. |
| `expectedCurrentVersionId` | string | yes | The Story's current version id when you read it. The write is refused with stale_version if the Story has moved on. |

Give exactly one of: `candidateId`, `candidateRef`.

Result:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `patch` | object | yes |  |
| `mediaAsset` | object | yes |  |
| `darkMediaAsset` | object | no | The row of the dark twin, when the candidate has one. |
| `replaced` | object | no | What a cover apply put aside, for images unapply: the front matter values and the body line the new cover took the place of. |
| `imageType` | string | no |  |
| `reviewStatus` | string | yes | One of: `unreviewed`, `human-verified`. |
| `savedVersion` | object | yes |  |

Errors: `candidate_closed`, `candidate_not_ready`, `checks_failed`, `human_required`, `image_type_unknown`, `not_found`, `source_not_allowed`, `stale_version`.

Example input:

```json
{
  "candidateId": "candidate-1",
  "target": {
    "kind": "story",
    "lineageId": "story-containment-note"
  },
  "use": "cover",
  "imageType": "cover-illustration",
  "alt": "A locked steel filing cabinet in an empty room.",
  "expectedCurrentVersionId": "item-story-containment-note-v7"
}
```

Example result:

```json
{
  "patch": {
    "bodyDirective": "::image{src=\"assets/containment/cover.png\"}",
    "frontMatter": {
      "image": "assets/containment/cover.png"
    }
  },
  "mediaAsset": {
    "id": "media-asset-1"
  },
  "imageType": "cover-illustration",
  "reviewStatus": "unreviewed",
  "savedVersion": {
    "versionId": "item-story-containment-note-v8",
    "versionNumber": 8
  }
}
```

## image_story_save

Save a Story's next version with its text and the pictures it names, uploaded through upload slots, in one step. It never publishes.

- Command: `papyrus images (no command offers it yet)`
- MCP tool: `image_story_save`
- Effect: write
- Agent may call: from `draft`
- Note: What `papyrus stories save-revision-from-files --images` runs once it has put each new picture to an upload slot. It runs in the image function with the site's own rights. The Story is read first and a stale version is refused before anything else. Each upload is then checked from the stored bytes (type, decoding, size, the dark twin's shape); one failure refuses the whole save, deletes what this request completed and records nothing. Each picture is copied to media/assets/<story slug>/<its file name> (numbered -2, -3 when the name holds other content, never overwritten; the same content keeps its path), each upload id in the text becomes the stored address, and the version is saved with the new pictures' MediaAsset rows, and the rows of the stored pictures the text names, in one conditional step. An upload the text does not name is refused.

Input:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `target` | object | yes | What the picture is for: a Story or a Reference. |
| `expectedCurrentVersionId` | string | yes | The Story's current version id when you read it. The write is refused with stale_version if the Story has moved on. |
| `body` | string | yes | The Markdown of the new version. Each new picture is named by its upload id where its address goes; the server puts the stored address there. |
| `frontMatter` | string | no | The YAML front matter of the new version, which may name an upload id too. Left out, the current front matter is kept. |
| `reason` | string | yes | Why, in plain words. It is recorded with who and when. |
| `stage` | string | no | The stage the Story moves to with this save. Left out, it stays where it is. |
| `rewrite` | boolean | no | True when the claims, the argument or the structure changed: the copy edit, the review lenses and skips reopen. Left out, the version is a tweak and keeps them. |
| `pictures` | array | yes | The new pictures. A picture already stored for the Story is named in the text by its stored address and is not listed. |

Result:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `versionId` | string | yes |  |
| `versionNumber` | integer | yes |  |
| `stage` | string | no |  |
| `measurements` | object | no |  |
| `pictures` | array | yes |  |

Errors: `not_found`, `stale_version`.

Example input:

```json
{
  "target": {
    "kind": "story",
    "lineageId": "story-containment-note"
  },
  "expectedCurrentVersionId": "item-story-containment-note-v7",
  "body": "::image{src=\"picture-upload-eyJ\" alt=\"A chart\"}\n",
  "reason": "Add the chart.",
  "pictures": [
    {
      "upload": "picture-upload-eyJ"
    }
  ]
}
```

Example result:

```json
{
  "versionId": "item-story-containment-note-v8",
  "versionNumber": 8,
  "stage": "reporting",
  "pictures": [
    {
      "filename": "chart.png",
      "role": "light",
      "srcPath": "assets/containment/chart.png",
      "outcome": "stored"
    }
  ]
}
```

## image_discard

Reject a picture, or a whole round (which keeps the placeholder). The private file is deleted; the record stays.

- Command: `papyrus images candidates discard`
- MCP tool: `image_discard`
- Effect: write
- Agent may call: from `draft`

Input:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `candidateId` | string | no |  |
| `roundId` | string | no |  |
| `reason` | string | yes | Why, in plain words. It is recorded with who and when. |

Give exactly one of: `candidateId`, `roundId`.

Result:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `discarded` | array | yes | The ids of the pictures that were discarded. |

Errors: `candidate_closed`, `not_found`.

Example input:

```json
{
  "roundId": "round-1",
  "reason": "Kept the placeholder."
}
```

Example result:

```json
{
  "discarded": [
    "candidate-1",
    "candidate-2"
  ]
}
```
<!-- /generated:image-operations -->
