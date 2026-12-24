# Newsletter

Specifications: [the readers chapter](../features_backend/readers/README.md) lists the features that prove what this page describes, in reading order.

Status: signup capture is Live. Sending infrastructure is Live for Shipped. The `newsletter` plugin with double opt-in subscriptions is Built (PPY-949d68) and enabled on Shipped (shipped.anth.us: double opt-in, the `/newsletter/*` pages, the branded email theme, alerts and the weekly roundup) and on Distinctive (a weekly roundup and ruling alerts). Unsubscribe, preferences, erasure, bounce and complaint suppression and the pause alarms are Built too (PPY-b5a699), as are roundup issues, admin approval and paced sending (PPY-3ae3b9). Alerts (PPY-d415c0) and the newsroom panel (PPY-4005de) are Built.

## What exists

A site can collect newsletter signups. There are two paths. Both only store the address.

### The signup plugin

The `signup` plugin ([plugins.md](plugins.md)) adds a `SignupEntry` model, one guest operation (`submitSignup`), a web component and a "Signups" panel in the newsroom.

- Enable it in the site's `papyrus.config.ts` with `backend: { plugins: ["signup"] }`. The default form is `newsletter`.
- Put the component on a page: `<papyrus-signup form="newsletter" endpoint="..." identity-pool="..."></papyrus-signup>` with the version 1 signup script from `/_plugins/`. The attributes are described in [plugins.md](plugins.md).
- The function checks the address, applies a honeypot field and a minimum fill time, and counts requests per address and identity. A web ACL rate limit is on by default.
- The entry id is a hash of the form and the lower-cased address, so a repeat signup changes nothing.
- Editors and admins read entries; guests cannot read anything.

### The public form endpoint

The built-in public form endpoint ([public-forms.md](public-forms.md)) accepts a post with form id `newsletter` and an `email`. It creates a `Message` with `messageKind: form_submission` and `messageType: newsletter_signup` (`amplify/functions/public-forms/core.ts`). Only editors and admins can read these Messages.

## Listing signups

- Plugin entries: the Signups panel in the newsroom.
- Public form messages: `papyrus reviews list-submissions --kind form_submission --form newsletter`. Add `--status all` to include handled ones and `--json` for machine output. `papyrus reviews mark-submission-handled` marks one handled. See [public-forms.md](public-forms.md).

Email addresses are personal data. Treat them like subscriber records.

## What does not happen today

- The signup plugin and the public form endpoint above send no email. Only the `newsletter` plugin (below) mails a confirmation.
- Only the `newsletter` plugin sends issues (see "Issues, approval and sending"). Nothing in the signup plugin or the public form endpoint does.

## Not built yet

Initiative PPY-31455f plans sending. Its milestones, with what is built:

- M1 (PPY-08dbd8): Amazon SES per site, double opt-in (built, see below), one-click unsubscribe.
- M2 (PPY-19a098): issues composed, approved by an admin and sent once (built, see below).
- M3 (PPY-024f96): automation and alerts (alerts: PPY-d415c0, see Alerts).
- M4 (PPY-df1d54): hardening.

## Email rendering

`papyrus_content.email_render` (pure Python, no network) turns Markus source into a responsive email: HTML with inline styles plus a plain-text alternative.

- `render_issue(subject=, markus=, theme=, footer=, preheader="", site_url=, list_name="")` renders a marketing issue. The footer carries the reason sentence, a manage link, an unsubscribe link, the site and the postal address. A blank address raises `PostalAddressMissing`. `EmailFooter.archive_url` (optional) adds an "All issues" link, in the HTML and the plain text,; the sender passes the list's `archivePath` under the site's base path, else the first roundup list's, else nothing. Without it the footer is unchanged. `list_name` (else the subject) is the label under the wordmark in a header band.
- `render_transactional(subject=, markus=, theme=, site_name=, site_url=, preheader="", action_url=None, action_label=None)` renders confirmation-style mail with a bulletproof button and a short footer. No address required.
- `theme_from_config(cfg, site_name)` builds an `EmailTheme` from the theme fields below.
- Markus runs with raw HTML disabled. Relative links and image sources become absolute against `site_url`; links with other schemes than http, https, mailto and tel are unlinked. A fixed tag-to-style map is inlined. The only `<style>` block holds a narrow-screen media query and a dark-mode override. No scripts, external CSS, web fonts or tracking pixels.
- Everything that is not Markus output (subject, preheader, footer fields) is escaped. The subject is collapsed to one line.
- Keep issues under 100 KB of HTML: Gmail clips at 102 KB. A test renders a long sample to guard the markup overhead.
- Preview: `poetry run python -m papyrus_content.email_render out.html` writes `out.html` and `out.txt` for a sample issue.

### Email theme fields

The `theme` block of the plugin config (`papyrus.config.ts`) is validated at synth time and again by `theme_from_config`. Colour and font values are CSS values: no `<`, `>`, `{`, `}`, `;`, quotes, backslash, backtick, `url(`, `expression(` or `@import`.

| Field | Meaning |
| --- | --- |
| `accent` (required) | Links, quote and callout rules, and the button fill unless `buttonFill` is set. |
| `text`, `background` (required) | Body text, and the page behind the email. |
| `surface`, `muted`, `fontFamily` | The content panel (default `#ffffff`), secondary text and rules (`#555555`), and the font stack. |
| `logoUrl` | An https image shown above the card in place of the site name, when there is no header band. |
| `headerBand`, `headerText` | A full-width band above the card holding the wordmark and, for issues, the list name in `labelFont`. `headerText` defaults to black or white, whichever reads on the band. |
| `buttonFill`, `buttonText`, `buttonBorder` | The bulletproof button: fill, label colour and a 1.5px border in this colour. Setting `buttonFill` or `buttonBorder` makes the button square with `11px 18px` padding and a 15px label; `buttonText` defaults to whichever of black or white reads on the fill. Without either the button is the plain rounded accent one. |
| `footerBand`, `footerText` | A band under the card with the wordmark, one mono line of underlined links (the site, All issues, Unsubscribe, Email preferences), the reason sentence and the postal address. |
| `wordmarkImageUrl`, `wordmarkAlt`, `wordmarkWidth`, `wordmarkHeight` | The brand mark as an image, since mail clients drop web fonts and `font-stretch`. The URL must be absolute https. Width and height (whole pixels, 1 to 2000, the size to display; supply a 2x image) are required with the URL and become `width` and `height` attributes. `wordmarkAlt` (default: the site name) is the image's alt text and the first line of the plain-text part. Without an image the bands show the site name as text. |
| `footerWordmarkWidth` | Optional. Draws the footer band's wordmark at this width (whole pixels, 1 to 400) instead of the header's size, reusing `wordmarkImageUrl` and its alt text; the height scales from `wordmarkWidth` and `wordmarkHeight`. About 110 gives a 26px-tall mark for a 168 by 40 wordmark. Needs `wordmarkImageUrl`. Setting it also switches the footer to the smaller design: plain mono lines (not uppercase) with the site named by its bare host (`shipped.anth.us`). Unset keeps the footer as it was. |
| `labelFont` | Font stack for the uppercase labels in the bands (default Menlo, Consolas, Courier New). |

A theme with none of the branding fields renders exactly as before (a test pins the markup). Links are always underlined and a button always has a text label, so nothing depends on colour. Dark mode, for a branded theme only: a `color-scheme: light dark` declaration and one `prefers-color-scheme: dark` block turn the page to `#1A1615`, the panels to `#26211F` and the text to `#F5F1EA`, while the bands and the button keep their own colours and text colours. Clients that invert colours themselves (some Gmail apps) may still shift a band.

## Sending stack

Status: Live for Shipped (PPY-874ad4).

Each site that will send newsletters gets its own CloudFormation stack, `papyrus-newsletter-sending-<siteId>`, from `infra/newsletter/papyrus-newsletter-sending.yaml`. It creates the SES identity for the sending domain with Easy DKIM and a custom MAIL FROM domain, the DNS records for them and for DMARC, a configuration set `papyrus-<siteId>` without open or click tracking, and an SNS topic `papyrus-newsletter-events-<siteId>` that carries delivery events. The stack for Shipped sends from `shipped.anth.us`; its identity, DKIM and MAIL FROM checks all pass.

The stack does not send mail and does not lift the SES sandbox. Parameters, the deploy command, verification checks and teardown are in `infra/newsletter/README.md`. The same identity and configuration set also carry the site's notifications (`docs/notifications.md`): messages are told apart by their tags, the newsletter ignores any event without a valid `sub` tag, and the bounce and complaint alarms and the pause stay with the newsletter plugin where it is enabled.

## The newsletter plugin: double opt-in

Status: Built (PPY-949d68), enabled on Shipped and Distinctive. This is the foundation: the subscriber store, signup and the confirmation email. It stands apart from the `signup` plugin above, which only stores an address.

### Enabling it

Prerequisites: the sending stack for the site is deployed (identity verified, configuration set `papyrus-<siteId>`), and the AWS account is still in the SES sandbox or has production access. In the sandbox SES delivers only to verified addresses, so a confirmation to an ordinary reader is refused until production access is granted. The signup form still answers "check your inbox" (it never reveals delivery), so check the function's logs for `confirmation_send_failed`.

```ts
backend: {
  plugins: [
    {
      name: "newsletter",
      siteId: "shipped",                                   // the sending stack's SiteId
      siteOrigin: "https://shipped.anth.us",               // the public origin; the plugin's links and redirects are built on it
      basePath: "",                                        // projection.json urls.basePath ("/posts" for dataparade.io/posts); omit for a site at the root
      computeRoleArn: "arn:aws:iam::<account>:role/<the CmsComputeRoleArn output>", // optional: PAPYRUS_COMPUTE_ROLE_ARN on the Amplify branch wins
      sendingDomain: "shipped.anth.us",
      fromAddress: "newsletter@<sendingDomain>",              // a mailbox name at sendingDomain
      fromName: "Shipped",
      theme: { accent: "#...", text: "#...", background: "#...", fontFamily: "...", logoUrl: "https://..." }, // branding keys: see "Email theme fields"
      lists: [
        { id: "weekly", name: "...", description: "...", kind: "roundup",
          schedule: { draft: "cron(0 13 ? * FRI *)", timezone: "America/New_York" }, issueType: "post", types: ["article"], archivePath: "/roundup/" },
        { id: "alerts-x", name: "...", description: "...", kind: "alert", rule: { sections: ["..."], tags: ["..."], types: ["..."] }, approval: "admin" },
      ],
      // configurationSet and eventTopicName default to papyrus-<siteId> and papyrus-newsletter-events-<siteId>.
    },
  ],
},
```

Invalid settings stop the synth with a readable message: unknown keys, a `fromAddress` off `sendingDomain`, duplicate or malformed list ids, a bad cron or time zone, a roundup without `archivePath` or without `types`. `schedule`, `issueType`, `types`, `archivePath`, `rule` and `approval` are validated now and used by the roundup and alert stories. An alert list with no `rule` matches every published item (the announce rung of the site's agent policy decides whether a person approves each one).

Enabling it is a backend deploy that adds one stack, `newsletter`: a DynamoDB table (retained), a customer-managed KMS key (rotation on, retained), the SSM SecureString `/papyrus/<siteId>/newsletter-key` (generated once, never overwritten, retained) and the `newsletter` Lambda (Python 3.12, arm64, 512 MB, 30 s). It adds no GraphQL model or operation. It publishes `custom.papyrusPlugins.newsletter` (`contract`, `fromName`, `basePath`, list ids, names, descriptions and kinds, `theme`) and `custom.newsletter.actionsFunction` to `amplify_outputs.json`; the CMS routes read both. The IAM role of the function may use the table and its key, read its one parameter, and send mail from `fromAddress` through the site's identity and configuration set only. Only the CMS compute role may invoke it (a resource policy). The CMS app can also take the function name from `PAPYRUS_NEWSLETTER_FUNCTION`.

The plugin needs the CMS app's `/api/*` routes (`app/api/newsletter/*`). They ship with Papyrus, so `papyrus-app sync` adds them to a site repo. A site without the plugin answers 404 on both.

### Routes and form

- `POST /api/newsletter/subscribe`: JSON `{email, lists, page, website, renderedAt, consent, formId}` (8 KB cap, same-origin `Origin` required, or a same-origin `Referer` when there is no `Origin`; `lists` is an array or a comma string). Answers `202 {"status":"check_email"}` for any valid-looking request, `400 {"status":"invalid_email"}` or `{"status":"invalid_lists"}`. A signed-in reader's `siteSubject` is stored with the profile when present; it is never required or logged.
- `POST /api/newsletter/confirm` (form field `t`, same-origin form post from the confirm page) confirms and answers `303` to `<base>/newsletter/confirmed/?lists=<ids>&token=<manage token>`; any failure answers `303` to `<base>/newsletter/expired/`. `GET /api/newsletter/confirm?t=` exists only for confirmation emails sent before the pages moved: it changes nothing and answers `302` to `<base>/newsletter/confirm/?token=`.
- `GET /api/newsletter/state?kind=confirm&t=`, `?kind=preferences&t=` and `?kind=lists&lists=a,b`: JSON for the pages' script (see below). Read only; a bad token answers `400 {"status":"invalid"}`, a function failure `502`.
- Web component `/_plugins/papyrus-newsletter@1.js` (written to the site bucket when the plugin is on):

```html
<script src="/_plugins/papyrus-newsletter@1.js" defer></script>
<papyrus-newsletter lists="weekly,alerts-x"
  consent="I agree to get the weekly email and alerts, and can unsubscribe at any time."></papyrus-newsletter>
```

Attributes: `lists` (comma separated list ids), `data-lists` (JSON array of `{id,name,description}` taken from `custom.papyrusPlugins.newsletter.lists`, labels the checkboxes; or set `window.papyrusNewsletter = { lists }` once), `consent` (the sentence shown and stored as evidence), `endpoint` (default `/api/newsletter/subscribe`), `form-id`, `label`, `button`, `success`. One list: no checkbox. Several: unticked checkboxes, at least one required. No inline script or style attribute, so it works under a strict CSP.

### People get clean URLs; `/api` is for machines

Rule (Ryan, for Papyrus core and every site): people never land on, and are never sent to, an `/api/...` URL. `/api/*` is only for machine endpoints: form POST targets, the RFC 8058 List-Unsubscribe-Post and JSON. Everything a person opens or ends up on is a real page of the site, served by the static projection, with the site's chrome, theme, light and dark, header and footer.

| Human (static pages, `<base>` is the site's `urls.basePath`) | Machine (`/api/newsletter/*`, at the host root) |
| --- | --- |
| `<base>/newsletter/confirm/?token=<confirm token>`: the Confirm button in the confirmation email. Names the lists, then a form posts to the confirm endpoint. | `POST confirm` (form `t`): confirms, `303` to `confirmed` or `expired`. |
| `<base>/newsletter/confirmed/?lists=<ids>&token=<manage token>`: "You are subscribed", names the lists, links to preferences. | `GET confirm?t=`: legacy; `302` to the confirm page. |
| `<base>/newsletter/preferences/?token=<manage token>`: tick lists, save, unsubscribe from everything, delete my data. `&msg=saved`, `&msg=unsubscribed` and `&step=delete` (the confirm step) are states of the same page; `?msg=deleted` (no token) says the data is erased. The "manage" link in every email. | `POST preferences` (form `t`, `action=save\|unsubscribe_all\|delete`, `confirm=1`, `l`): `303` back to the preferences page, or `expired`. `GET preferences?t=`: legacy; `302` to the page. |
| `<base>/newsletter/unsubscribe/?token=<manage token>[&list=<id>]`: a button. The footer unsubscribe link in every email. | `POST unsubscribe` (form `t`, `l`, `page=1`): `303` to `unsubscribed`, or `expired`. `GET unsubscribe?t=&l=`: legacy; `302` to the page. |
| `<base>/newsletter/unsubscribed/?lists=<ids>&token=<manage token>`: the result, with a link to preferences to re-subscribe. | `POST unsubscribe?t=&l=` with `List-Unsubscribe=One-Click` (RFC 8058, from mail providers): `200 Unsubscribed.`, never a redirect. The only machine URL in an email, in the `List-Unsubscribe` header. |
| `<base>/newsletter/expired/`: an expired, used or invalid link, a cross-site post, or a function failure. One generic page. | `GET state?kind=confirm\|preferences&t=` and `?kind=lists&lists=`: JSON for the pages. |

The pages are always the directory form (`newsletter/confirm/index.html`), whatever `urls.style` says, because the emails link to those exact addresses. The edge serves them from the S3 projection like any other page; the CMS app is only behind `/api/*`.

- **Projection.** When `newsletter` is in `PAPYRUS_PLUGINS`, the standard projector writes the six pages (`src/papyrus_content/projection/standard/newsletter_pages.py`) through the normal page template, so they have the site's full chrome. They are `noindex` (meta and `robots`), carry `<meta name="referrer" content="same-origin">` so the form posts send the site's real `Origin`, and have no Markdown twin and no place in any sitemap, `llms.txt`, `llms-full.txt` or feed. The bodies use the standard front end's classes (`markus-document`, `markus-button` with `data-variant="secondary"`, `markus-actions`, and small baseline classes in `markus-components.css`), so a site's theme styles them with no newsletter-specific CSS. A full projection (`project --all`, the post-deploy render that `reprojectOnDeploy` runs, `project_listings`) writes them, and enabling the plugin on an existing site needs one. A site without the plugin has no such pages. A page left behind by an earlier version, `_plugins/newsletter-shell/index.html`, is owned by the reconcile and removed. A reconcile never deletes the six pages unless the verified deployed plugin list lacks `newsletter`; a CLI run reads the list from `amplify_outputs.json` (`custom.papyrusPlugins`) or `PAPYRUS_PLUGINS`, and refuses when it is unknown or differs.
- **Script.** `/_plugins/papyrus-newsletter-pages@1.js` (written with the other plugin assets, an external script, no inline script or style) reads `token`, `list`, `lists`, `msg` and `step` from the query string. It fills the hidden `t` (and `l`) fields of the forms, which post to the machine endpoints, and asks `/api/newsletter/state` for list names and, on the preferences page, the subscriber's state. A link that is no good sends the browser to the expired page with `location.replace`. Without JavaScript a page shows "This page needs JavaScript." and no form; nothing links to `/api`.
- **basePath.** A site under a base path (`dataparade.io/posts`) sets the plugin's `basePath` to its `urls.basePath` (`"/posts"` or `"posts"`; validated as lowercase path segments, at most three). The function builds email links with it (`SITE_BASE_PATH`), the CMS routes redirect to `<base>/newsletter/...` (it is in the public settings), and the projector writes the pages under it. The machine endpoints stay at `/api/newsletter/*` on the host root, like the signup component's. The two settings must be kept equal by hand.
- **Headers.** The projected pages are ordinary static pages. The `/api` redirects send `Cache-Control: no-store` and `Referrer-Policy: no-referrer`.
- **Failures.** The edge turns an origin 403 or 404 into the site's 404 page, so the routes never rely on them for a person: a failed form post from a page is a `303` to the expired page, and only transport problems no browser form can cause (wrong content type, oversize body, an unknown action) answer JSON.

### Same-origin form posts and the edge

The subscribe, confirm and preferences posts must come from the site's own pages: `Origin` equals the public site origin (`PAPYRUS_SITE_ORIGIN`), or, when the browser sent no `Origin`, `Referer` is on that origin. `Origin: null` is never accepted (RFC 8058 unsubscribe, which has no origin check, is the one exception). A refused subscribe answers **400** JSON. A refused confirm or preferences post is a `303` to the expired page, so a person never sees an `/api` answer. Never 403 or 404: the CloudFront distribution replaces an origin 403 and 404 with the site's `/404.html` ("Page not found"), which hides the real answer. Use 400, 409, 410 or 422 for failures a reader can see.

The projected pages carry `<meta name="referrer" content="same-origin">`. They must not say `no-referrer`, because a browser then sends `Origin: null` on its form posts. That was the cause of "Confirm subscription" landing on the site's 404 page (found on Shipped).

### What subscribing does

The answer is `check_email` whatever the site knows about the address. A bot (filled `website` field, or a form submitted within 2 s or after 24 h) is accepted silently and nothing happens. Rate limits: 5 per visitor address per 10 minutes, 3 per subscriber per hour, 300 per site per hour; a limited request is still answered `check_email`, sends nothing and logs a CloudWatch EMF metric (`SubscribeRateLimited`, dimension `Scope`). A suppressed address gets nothing.

- New address: a `pending` profile with the consent evidence (`requestedAt`, `formId`, `pageUrl`, the exact wording the form showed, a keyed hash of the visitor address), `pending` list rows, a fresh nonce, and the confirmation email. Pending profiles expire after 30 days (DynamoDB TTL).
- Pending (or unsubscribed) address: a fresh nonce and list set replace the old ones, the earlier link stops working, and the confirmation is resent.
- Confirmed address asking for a new list: a confirmation for only the new lists. Nothing new: nothing happens.
- Confirming (the POST from the confirm page): the token must be valid, unexpired (72 hours) and carry the profile's current nonce, which is cleared at once, so a link works once. The profile becomes `confirmed` (with `confirmedAt`, the confirming IP and user agent), the list rows become `subscribed` with `gsiList` set, and the response includes a manage token for the later preferences story.

The confirmation email is built by `email_render.render_transactional` (theme from the plugin's `theme`), sent with SESv2 from `"<fromName>" <fromAddress>` with the configuration set and the tags `site` and `kind=confirm`.

### Data model

One DynamoDB table (not a GraphQL model; subscriber data never appears in the content API). Keys `pk`, `sk`; TTL `expiresAt`; GSI `byList` on `gsiList` + `sk` (keys only); on demand; customer-managed KMS key; point-in-time recovery off so erasure is real.

| pk | sk | Holds |
|---|---|---|
| `SUB#<hid>` | `PROFILE` | `email` (normalized), `status` pending / confirmed / unsubscribed, `createdAt`, `updatedAt`, `rev`, `siteSubject?`, `confirmNonce?`, `consent` {`requestedAt`, `formId`, `pageUrl`, `wording`, `requestIpHash`, `confirmedAt`, `confirmIp`, `confirmUserAgent`}, `history` [{`at`, `event`}] capped at 50 |
| `SUB#<hid>` | `LIST#<listId>` | `status` pending / subscribed / unsubscribed, `at`; `gsiList` = list id only while subscribed on a confirmed profile |
| `SUPP#<hid>` | `SUPP` | suppression (`reason`, `at`); checked before every send. Written by a later story. |
| `RATE#<kind>#<key>#<window>` | `RATE` | request counters with TTL |

`hid` = hex(HMAC-SHA256(hashKey, lowercased trimmed address))[:32]. A profile is replaced only if its `rev` is the one that was read, in one transaction with its list rows. `hashKey` and the token key are HKDF-SHA256 derived (salt `papyrus-newsletter`, info `hash` / `token`) from the SSM parameter, which the function reads once per container. Later stories add `ISSUE#`, `ALERT#`, `ROUNDUP#` and `STATE` rows to the same table.

### Tokens

`v1.<base64url(json)>.<base64url(hmac-sha256)>`, the HMAC over `v1.<base64url(json)>` with the token key, compared in constant time. The JSON holds `h` (hid), `p` purpose (`confirm` or `manage`), optionally `l` (list ids), `n` (nonce) and `e` (expiry, epoch seconds). Confirm tokens carry `n` and `e` (72 hours) and are single use. Manage tokens (for the unsubscribe and preferences stories) have no expiry and die with the subscriber record.

### Unsubscribe, preferences and erasure (PPY-b5a699)

Status: Built, live on Shipped and Distinctive.

- **Links.** `papyrus_content.newsletter.links` exports `make_manage_token(hid)`, `manage_urls(hid, list_id=None)` and `page_url(origin, base_path, page, query)` for the sender. `manage_urls` returns `{"manage_url": <origin><base>/newsletter/preferences/?token=<token>, "unsubscribe_url": <origin><base>/newsletter/unsubscribe/?token=<token>[&list=<listId>], "one_click_url": <origin>/api/newsletter/unsubscribe?t=<token>[&l=<listId>]}`. The first two are for people (email footers); `one_click_url` goes only in the `List-Unsubscribe` header. The confirmation email's button goes to `<origin><base>/newsletter/confirm/?token=<token>`. They read `KEY_PARAMETER`, `SITE_ORIGIN` and `SITE_BASE_PATH` from the environment (or take `keys=`, `site_origin=` and `base_path=`). No address ever travels in a link. Confirming a subscription returns a manage token, and the confirmed page links to the preferences page with it. The preview and test-send renders use `#preview` and `#test` placeholders, not links.
- **`POST /api/newsletter/unsubscribe?t=&l=`** accepts RFC 8058 one-click: a POST from a mail provider's servers with the body `List-Unsubscribe=One-Click`. It has no same-origin check, accepts any content type, answers `200` with `Unsubscribed.` and is idempotent (a repeat, or a token whose subscriber was erased, still answers 200; an invalid token is 400). A POST needs that marker or `page=1` from the unsubscribe page, which gets a `303` to the unsubscribed page. `GET` changes nothing and answers `302` to `<base>/newsletter/unsubscribe/?token=&list=`.
- **Preferences.** The page (state from `GET /api/newsletter/state?kind=preferences&t=`) lists every list with a tick for the ones the subscriber has, with the address masked (`r***@example.com`). The same-origin form `POST` to `/api/newsletter/preferences` has three buttons: save (the ticked set becomes the subscription), unsubscribe from everything, and delete my data, which first redirects to the page's confirm step (`&step=delete`). Ticking a list again re-subscribes with no new opt-in, because the manage token proves control of the inbox. If the address was suppressed for a bounce or complaint, a deliberate re-subscribe removes the `SUPP#` row and the address from the SES account suppression list (`DeleteSuppressedDestination`); a manual suppression is never lifted this way.
- **Function actions** (added to the dispatch table): `preferences_state`, `update_preferences`, `unsubscribe` (token, optional list; none means all), `delete_subscriber` (token), `admin_erase` (email, for the newsroom panel) and `resume_sending`. The last two do no authorization themselves: only the CMS compute role can invoke the function, and the public routes never send them. The newsroom story must check the admin group before calling them.
- **Erasure** removes `PROFILE`, every `LIST#` row, the `SUPP#` row and every send-ledger row of the subscriber. Ledger rows are found through the sparse GSI `byHid` (partition key `gsiHid`, keys only): the sender must write `gsiHid = <hid>` on every `ISSUE#<id>` / `SEND#<hid>` row (`records.LEDGER_HID_ATTRIBUTE`). That costs one attribute per row and no second write, where a profile list of issue ids would cost an update per send. Rate counters (2 hours) and the event log (90 days, below) expire by TTL.
- **Suppression.** `suppression.is_suppressed(hid)` is for the sender, as is `pause.is_paused()`. The confirmation email carries the `sub` tag too, so a permanent bounce of a confirmation also suppresses.

### SES events and the pause

The plugin stack subscribes the function to the sending stack's SNS topic (`papyrus-newsletter-events-<siteId>`, by literal name; the sending stack must exist first). Events map back to a subscriber with the message tags `sub` (subscriber id), `issue` and `list`; an event with no valid `sub`, from another site, or of another type (Send, Open, ...) is ignored.

| Event | Effect |
|---|---|
| Bounce, Permanent | `SUPP#` row (`bounce`), unsubscribe from every list, history entry; with an `issue` tag the ledger row becomes `bounced` and `counts.bounced` goes up |
| Bounce, other types | counted only (`counts.softBounced`); nothing else changes |
| Complaint | `SUPP#` row (`complaint`), unsubscribe from every list; ledger `complained`, `counts.complained` |
| Delivery | ledger `delivered`, `counts.delivered` (never overwrites a bounce or complaint) |
| Reject, Rendering Failure | ledger `failed`, `counts.failed` |

Ledger and counter updates are conditional and happen once per change, so duplicate notifications count once and a missing ledger row or issue is a no-op. Every handled event also writes a row `EVENTS` / `<iso>#<messageId>#<type>` with only the subscriber id, type, issue, list and bounce type, which expires after 90 days; the newsroom history will read these.

Two CloudWatch alarms (`papyrus-newsletter-<siteId>-bounce-rate`, `-complaint-rate`) evaluate `IF(sent >= 50, FILL(events, 0) / sent, 0)` over a 24 hour period on the metrics `Send` and `Bounce` or `Complaint` (namespace `AWS/SES`, dimension `ses:configuration-set` = the configuration set, written by the sending stack's CloudWatch destination). Thresholds are 4% bounces and 0.08% complaints; missing data does not alarm. They notify the SNS topic `papyrus-newsletter-alarms-<siteId>`, which invokes the function. On ALARM the function turns the configuration set's sending off (`PutConfigurationSetSendingOptions`, IAM limited to that set) and writes `STATE` / `SITE` `{paused: true, reason, pausedAt}`; `resume_sending` turns both back. The metric names follow the SES documentation for CloudWatch event destinations and were not checked against a live account.

### Live check with the mailbox simulator

`python -m papyrus_content.newsletter simulate --site-id <id> --from-address <address on the sending domain> --from-name <name> --outcome success|bounce|complaint --hid <32 hex subscriber id> [--issue <id>] [--list <id>]` sends one tagged test message through the site's configuration set to the matching Amazon SES mailbox simulator address, so no inbox is involved. `--dry-run` prints the request. Run it with credentials that may send from the identity, then look for the `EVENTS` row, the `SUPP#` row and the ledger update.

### Known gaps

The sender (PPY-3ae3b9) writes `gsiHid` on every ledger row, as above, so erasure finds them. Events carry the subscriber id, a pseudonym, so the 90 day event log is not erased with the subscriber; it expires. A form left open more than 24 hours is accepted silently and sends nothing; the reader has to reload and try again.



## Issues, approval and sending

Status: Built (PPY-3ae3b9), on the Announcement and Delivery records since PPY-1e75aa. The newsroom Newsletter panel (below) drives these operations.

**A roundup issue is an Announcement and one email Delivery, and nothing else.** The Announcement's once-only key is `roundup:<list>:<local ISO week>` (`2027-W02`; a manual draft gets `roundup:<list>:issue-<id>`) and it announces the Stories the issue carries at the versions it read. The Delivery (channel `email`, the site's sending account, audience the list, approval `hard`) holds the issue's **words as a file in S3** (a Markus body that begins with the subject as a `# ` heading; the catalog row holds only the key and hash), who approved which version and the time it goes (`releaseAt`), the fan-out counts, the attempt log and, once the issue is archived, its page as the result address (`resultUrl`). The panel's issue id is the Delivery's id. There are no `ISSUE#` or `ROUNDUP#` rows and nothing about an issue in DynamoDB but the readers' send ledger: `ISSUE#<token>` / `META` (the counters: queued, sent, failed, suppressed, skipped, delivered, bounced, complained; the event being sent; when every message was queued) and `ISSUE#<token>` / `SEND#<hid>` (one row for each reader, claimed before SES is called). The token is 16 hex characters made from the Delivery's id (`issue_records.ledger_token`); one ledger serves every attempt of the Delivery, so a send that resumes after a pause skips the readers an earlier attempt handled (the ledger moves to Caducus with PPY-824c14). Code: `issue_records.py` (the words, the period, the status), `issues.py` (the operations), `roundup.py` (assembly and the archive Story), `plugin_email.py` (the transport), `send.py` (start and the worker), `ledger.py`.

**The status the panel shows** is the Delivery's state: `draft` (words and no approval of the newest version), `scheduled` (that version is approved and the time has not come), `sending` (an attempt is open), `sent`, `blocked` (no postal address, or the site paused), `stopped` (an admin stopped the attempt, or every mail failed) and `cancelled` (withdrawn or replaced). An edit after the approval (a newer version than the approved one: `Versions.save`, the draft editor, the assembler) makes it `draft` again with the note "edited after approval; approve again", because the approval names a version (`Deliveries.is_approved`).

**Sending goes through the account's one worker** (`attempts.AccountWorker`). `start-send` opens attempt N (event `delivery:<id>:a<N>`) only on a releasable Delivery, and hands it to `PluginEmail`, which renders the words once, keeps the HTML and text as files of the Delivery (`render-html-<hash>`, `render-text-<hash>`, S3), opens the counters for the event and queues the readers; the worker mails them and the attempt closes `sent` when every queued reader is accounted for (`failed` when every mail failed, `refused` with a pause). The Delivery's counts are recomputed from the ledger's rows, never added to. Caducus is the transport the records are designed for (`email_channel.CaducusEmail`); until the readers move to it this plugin is the email account's one worker and the site's engine must not also hand roundup Deliveries to Caducus.

**The drafts that existed before the move** (`ISSUE#` rows in `draft`, `awaiting_approval` or `blocked`) are converted once by the same command that converts the sent ones (below), into `ready` Deliveries with no approval, under the week's key, so the week's run finds them. Nothing reads the old rows after that; the conversion is the only reader (`legacy_issue_rows.py`).

With the site's quality floor on (plugin setting `floorStars`, equal to `quality.floorStars`; [the quality floor](quality-floor.md)) a roundup draft names only the Stories rated at or above it. Without `floorStars` every published item of a declared type is drafted.

**What the inserter chooses** (`newsletter/selection.py`, one pure function; specified in `features_backend/readers/newsletter-roundup-inserter.feature`). A roundup list declares the Story types it carries (`types`, required, no default of everything), so wiki pages and other kinds never qualify. An item belongs to the window by when it became eligible, the later of its publication and the moment it reached the floor, so a late-rated older article counts as new once. The window runs from the end of the list's last sent issue to now; with no sent issue it opens at the start of the current ISO week in the list's time zone. No number of days and no cap on items is configured. A Story an earlier sent issue carried qualified before that issue went, so the window (it opens at the end of the list's last sent Delivery) keeps it out; the old `entryIds` on an issue row are gone. One entry per story group (same document, same story) in an issue and across issues, first eligible wins; the group lookup is a seam that is not wired yet (the Reference dedupe groups are PPY-24fdf4), so today no item is in a group. Inside a section slot the order is the shared quality order (`quality_ranking.rank`), except where a person pinned a position; people's exclusions and pins are inputs of the function, supplied once the living issue Story exists (PPY-4108ef). Everything refused (wrong type, retired, below the floor, already sent, removed by a person, duplicate) is listed under a `## Left out` section, each line with its reason, that the editor deletes before sending. A scheduled period with nothing selected makes no draft.

A roundup issue is written as the words of its Delivery (the draft editor and the assembler save new versions; the older editor of an issue Story is not used for a new issue). The list's `issueType`, which a site must set (there is no default: it is the Story type the site uses for its periodic email, usually `post`), is the type of the issue's **archive Story**: when the send finishes the plugin makes that Story from the words that went out (the subject as its title, the rest as its body, the address `<archive section>/<local date>`, the next free address when another issue went the same day), publishes it through `content-actions` (`publishItem`), so the standard front end gives it a page, a Markdown twin and an `llms.txt` entry, lists it on the archive page, and records the page as the Delivery's `resultUrl` and releases the Announcement. Publishing can fail after the mail is out: the Delivery stays `sent` with no address and the `archive-issue` task (`{"task":"archive-issue","issueId":...}`) finishes it.

### Links in a slot's blurb

Built (`newsletter/slot_links.py`, PPY-cb3cc9; not yet called by a save path): any link in a slot's blurb must be the slot's own Story page or appear in that Story (its text or its listed links), compared without scheme, `www.` or a trailing slash. `link_problems` returns one plain sentence per link that is neither, so a save can be refused naming it. Spec: `features_backend/readers/newsletter-slot-links.feature`.

### Retiring this plugin's issue, approval, schedule and send code (PPY-4108ef)

The living issue, one document that fills through the week and that people steer, is built on the Announcement and Delivery records ([notifications](notifications.md)), and the copy of its rules that was here is gone. The rest of this section is what a site on this plugin still sends with: `issues.py`, `issue_records.py`, `scheduler.py`, `ledger.py`, `plugin_email.py`, `compose.py`, `send.py`, `worker.py`, `roundup.py`, `selection.py`, the issue routes of `handler.py` and `panel.py`, `amplify/plugins/newsletter/sending.ts` and the console's Newsletter panel. It is deleted, and nothing is kept beside it, once this is true, in order:

1. The notifications path has mailed a real issue on a site that never had this plugin (Machines on Machines).
2. On each site that has this plugin: no issue is scheduled or sending, its weekly draft schedule is off, and `announcements/issue_conversion.py check` finds a Delivery for every sent `ISSUE#` row.
3. The site has the notifications plugin beside this one, with the same list ids, and `migration_cli plan`, `run` and `verify` are clean; signup and preferences then go to the notifications pages.
4. The site's lists document has its weekly list (a person has seen the console's draft editor for it) and one issue has gone out through it.
5. The site's config drops this plugin, and its old newsletter page addresses lead to the notifications pages.

The code goes in the first release after the last such site has done step 5: a site cannot take that release before.

### Issue lifecycle

```mermaid
stateDiagram-v2
    [*] --> draft: schedule assembles the week, or a manual draft
    draft --> scheduled: admin approves the newest version for a time
    scheduled --> scheduled: admin approves again (new time)
    scheduled --> draft: admin cancels
    scheduled --> draft: an editor saves a newer version (waits for approval again)
    scheduled --> blocked: start-send finds no postal address, or the site paused
    blocked --> scheduled: cause fixed, admin approves again
    scheduled --> sending: start-send passes every check and opens an attempt
    sending --> sent: every queued address is accounted for
    sending --> stopped: admin stops it, or every mail failed
    sending --> blocked: the site is paused
    sent --> [*]: archive Story published, its page is the result address
```

A `blocked` issue is fixed at its cause (configure the address, resume the site) and approved again; the next attempt resumes the send and skips every reader the earlier attempt handled.

### Archive: what a site puts in projection.json

The projector decides a page by section, and which Item types it projects by `listings.types`. A site archives its roundup with exactly this, where `roundup` is the last segment of the list's `archivePath` (`/roundup/`) and `newsletter_issue` is its `issueType`:

```json
{
  "urls": {
    "style": "directory",
    "sections": {
      "roundup": { "base": "roundup", "label": "Roundup", "description": "Every weekly issue.", "feed": false }
    }
  },
  "listings": { "types": ["article", "post"] }
}
```

Core change (PPY-3ae3b9): until now only `article` and `page` Items were projected whatever the settings; the projector now also projects every type in `listings.types` (`StandardMarkusProjector.projectable_types`, `PublishedContentSource.extra_types`). Sites that do not list a type project nothing for it, as before. `feed: false` keeps issues out of the site feed. A roundup draft names each Story's page from the site's own `urls` settings, the block of `projection.json` the deploy hands the function as `SITE_URLS_JSON` (`papyrus_content.story_address`, the same source the X announcements use; PPY-8086a8): the style, the base path, the URL group of the Story's section or type, and the id address. Nothing is rebuilt from the section and slug, and the sitemap is not read. A Story the settings give no page to, or a function that was not given the settings, leaves the Story out of the issue under `## Left out` with the reason, unlinked. The plugin setting `itemUrlStyle` is gone: a site that still sets it is refused. `archivePath` is one path segment because it is also the Item section and the `urls.sections` key.

The issue type is a Story type like any other: the site lists it in `urls.types` or `listings.types` so the projector builds its pages, and the board, the Type buttons and the Stories list all include it. A site whose stored issues carry another type string keeps it by naming that string as `issueType`; nothing rewrites stored types.

### Drafting the roundup

Each roundup list gets an EventBridge Scheduler schedule (`CfnSchedule`) from `schedule.draft` in `schedule.timezone`, which invokes `newsletter` with `{"task":"assemble-roundup","listId":...}`. The task:

- takes the published, non-issue, non-translation Items of the list's declared `types` that became eligible after the last sent issue of that list (else the start of the current ISO week), through the inserter's rules above;
- makes the Announcement `roundup:<list>:<local ISO week>`, which announces the Stories the issue carries, and its one email Delivery (`ready`, approval `hard`, nobody has approved a version) whose words begin with the subject `<list name>: <date range in the schedule's time zone>` as a `# ` heading, then an intro placeholder line and the items grouped by section slot in quality order (linked title, then the front matter description, summary, dek or standfirst);
- is once-only for the list and local week because that key is the Announcement's id, created with a condition (a crash between the Announcement and the Delivery is finished by the same call; the answer says `exists` when the week already has its issue, made by this task, by the list's schedule agent, or by the conversion of an old draft);
- writes nothing when the window has no items (it logs `roundup_empty`).

No LLM is involved. Section headings are the Item section names, capitalised; links use `<siteOrigin>/<section>/<slug>` in the site's URL style.

### Operations (for the newsroom panel)

Eight Amplify custom operations (six more for the panel, below), all `input: AWSJSON` in and `AWSJSON` out. AppSync admits the groups below; the function checks the identity claims again. They enter through a thin function (`papyrus-newsletter-ops`) that forwards the verified claims and the input to `newsletter`. The recipient of a test send is the caller's own `email` claim, never the input.

| Operation | Kind | Groups | Input | Output |
|---|---|---|---|---|
| `newsletterIssues` | query | editor, admin | `{listId?, status?, limit?}` (limit 1 to 200, default 50) | `{ok, issues: [Issue]}` newest first |
| `newsletterIssue` | query | editor, admin | `{issueId}` | `{ok, issue: Issue + contentHash?, editedSinceApproval?}` |
| `newsletterPreview` | query | editor, admin | `{issueId}` | `{ok, subject, html, text, bytes, postalAddress, contentHash}` (footer links are `#preview`) |
| `newsletterApproveIssue` | mutation | admin | `{issueId, sendAt}` ISO 8601 | `{ok, issue, adjusted, warnings: []}` |
| `newsletterCancelIssue` | mutation | admin | `{issueId}` | `{ok, issue}` |
| `newsletterStopIssue` | mutation | admin | `{issueId}` | `{ok, issue}` |
| `newsletterTestSend` | mutation | editor, admin | `{issueId}` | `{ok}` |
| `newsletterCreateDraft` | mutation | editor, admin | `{listId}` (a roundup list) | `{ok, status: "created", issueId, announcementId, items}` |

`Issue` is `{issueId, announcementId, listId, listName, kind, subject (on `newsletterIssue`), status, sendAt, approvedBy, approvedAt, sentAt, counts: {queued, sent, failed, suppressed, skipped, delivered, bounced, complained}, note, archiveUrl, createdAt, updatedAt}`, read from the Delivery; `issueId` is the Delivery's id and absent fields are omitted. The list reads the account's Deliveries newest first and stops at its limit (an index, not the table); a sent issue's counts are refreshed from the ledger when `newsletterIssue` reads it. `sendAt` is stored in UTC. A failure is `{ok: false, error, message}` with `error` one of `forbidden`, `not_found`, `invalid_state`, `item_missing`, `render_failed`, `bad_request`, `no_address`, `postal_address_missing`, `unavailable`.

Approval renders the Delivery's newest words (a body that does not render is refused), approves that version (`approvedVersion`, `approvedBy`, `approvedAt` on the Delivery), moves the Delivery's release time to `sendAt` and creates the one-time schedule `papyrus-nl-<siteId>-<token8>` at `sendAt` (UTC, `ActionAfterCompletion: DELETE`, flexible window off). A `sendAt` in the past or under two minutes ahead becomes now plus two minutes (`adjusted: true`). Approving again updates the same schedule. `warnings` says so when the postal address is not configured yet. Cancelling deletes the schedule and takes the approval back, which returns the issue to `draft`.

### A landing page for every issue (PPY-0c1aac)

An email is clipped by Gmail past 102 KB, so the assembler stops filling an issue where the size limit says (`maxEmailBytes`, 92,000 bytes unless the list sets another, which leaves 10 KB of headroom for a site's own theme, name and links; the measure uses the longest site name, address and links, so the footer is never clipped) and records the Stories it left out as "the issue's email is full".
A delivery list can give each issue a web page that holds the whole issue. Set both `issueType` (a Story type) and `archiveSection` (a section of the site) on the list: either both or neither,
and the settings are refused when the section does not exist on the site. A list with neither has no page and no closing line.

- **At assembly** the page is made as an unpublished Story of that type in that section, once per issue (its once-only key names it, so a reassembly finds it). Its public id, and so its address,
  is fixed from then on. Its words are the email's own intro, then the Stories in the email, then those left out for size, each in the form of the email's entry: its headline linked to its own page, its picture when it has one, then its summary. The lead Story's picture opens the page and is not repeated. A Story is matched by its identity, never its address, so it cannot be in both lists. A refill also points each machine-written entry at its Story's current public address (a person's own words are left alone). The words are saved as a new draft only when they change.
- **The closing line** is the issue's last block when anything was left out: "N more stories didn't fit in this email. Read all of the issue on the web." linking to the page's address. It is
  the machine's block: a refill removes it, fills, and puts it back, and it is kept out of the size of the fill by reserving room for it, so adding it can never pass the limit. A person approves
  the exact words, and nothing rewrites an approved Delivery.
- **At send time** the issue is measured again (with the closing line), the page is published, and the site's sitemap must list the page at the address in the email. When it does not (the site has
  not been rebuilt yet, or lists it elsewhere) the Delivery waits (`waitingFor: landing page`) and is tried again five minutes later. The email never goes with a link that does not work.

### Sending

`start-send` (fired by the schedule) re-validates, in this order, and opens no attempt if any check fails:

1. The Delivery is releasable: ready, its release time has come, and the version that goes is the approved one. If a newer version was saved the issue waits for approval again ("edited after approval; approve again") and nothing is sent.
2. The postal address resolves (below). If not: `blocked`, "postal address missing".
3. The site is not paused. If it is: `blocked`, "paused".
4. The issue renders and is under the size limit.

Then the account's worker opens attempt N and hands it to the plugin's transport (`plugin_email.PluginEmail`), which renders the issue once (the reason sentence, the postal address and a manage and an unsubscribe link placeholder), keeps the HTML and text as files of the Delivery in S3, opens the counters `ISSUE#<token>` / `META` for the event, and sends every subscriber id from the list's `byList` index to the SQS queue in messages of up to 50 (`{issueId: token, deliveryId, eventId, render: {html, text}, hids}`). Asking again while an attempt is open settles it and hands nothing over twice.

The worker (`papyrus-newsletter-send-<siteId>`, SQS batch size 1, reserved concurrency 1, timeout 180 s, queue visibility timeout six times that, three receives then the dead letter queue) handles a message like this:

- the Delivery is reloaded; if it is no longer `sending` on this event (stopped, blocked, sent) the message is dropped, and the site being paused ends the attempt `refused` with the pause, which blocks the issue;
- for each subscriber id: `suppressed` if suppressed, `skipped` if the profile is not confirmed or the membership is not subscribed (both are written to the ledger and counted once);
- otherwise the ledger row `ISSUE#<token>` / `SEND#<hid>` is created with `attribute_not_exists` **before** SES is called. A failed condition means it was handled: a row still `claimed` (a worker died after claiming) is counted `failed` with error `interrupted` and never mailed;
- SESv2 `send_email` with Simple content, `List-Unsubscribe: <unsubscribe URL>` and `List-Unsubscribe-Post: List-Unsubscribe=One-Click`, the configuration set and the tags `site`, `list`, `issue` (= the token), `sub` (= the subscriber id); a throttled call sleeps 1, 2 and 4 seconds and tries again; any other error is recorded as `failed` with its code;
- the row becomes `sent` (with the SES message id) or `failed`, and the counter is incremented, in one transaction;
- calls are spaced to the account's `MaxSendRate` (from `sesv2 get_account`, cached five minutes, never below one a second);
- when too little time remains, the unprocessed ids go back to the queue as a new message;
- when `sent + failed + suppressed + skipped` reaches `queued` the worker settles the attempt (a conditional write on the Delivery's revision, so exactly one invocation closes it): it closes `sent` (or `refused` when every mail failed), writes the Delivery's counts from the ledger's rows, and archives the issue (see above).

SES custom headers need a boto3 whose SESv2 model has `Simple.Headers`; the function bundles `boto3>=1.35.8` and a test fails if the installed one lacks it.

### Test send

`newsletterTestSend` mails one copy of the Delivery's newest words to the signed-in editor's own address: subject prefixed `[Test]`, the real footer with non-working `#test` links, no unsubscribe headers, no ledger row, and only the tags `site` and `kind=test`. It still needs the postal address.

The command line and the hosted tools do the same as the panel, as the person signed in (PPY-e490d0): `papyrus announcements issues list [--list-id L] [--status S] [--limit N]` (each issue's id, which is its Delivery's id, list, status, send time, counts and console link), `issues show DELIVERY` (the same, with its lead and the titles of its entries) and `deliveries test-send DELIVERY [--dry-run]`. **Reading is the same on every site**: `issues list` and `issues show` read the announcement records (the email Deliveries whose Announcement has the once-only key `roundup:<list>:<date>`, `announcements/roundup_issues.py`), so they need neither this plugin nor its operations; 6.35.0 asked `newsletterIssues` and failed on a site that sends through the `notifications` plugin. **The test send is the site's own mailer.** On a site with the `notifications` plugin the command reads the issue's newest words and its list from the records and calls `notificationsTestSend` (a thin AppSync function, `amplify/plugins/notifications/ops`, invokes the plugin's email function, which already holds the notifications settings, the postal address parameters and the SES rights; `notifications/trial_send.py`). That function renders the issue as a real one (the site's name, theme, footer and postal address, through `ThemedRenderer`), prefixes the subject with `[Test] `, mails one copy with placeholder manage and unsubscribe links and no delivery tag, and touches no record: nothing is approved, scheduled, released or counted. The recipient is the verified `email` claim of the identity AppSync passed on; the command has no address argument and an address in the input is ignored. The answer, and a dry run's answer, name that address (`to`), so a person can check where the copy goes before sending. The answer carries the mail provider's message id and the size of the HTML. `papyrus announcements copies show <message id>` says what the provider reported for that copy (delivered, delayed, bounced, complained, rejected, or not confirmed), kept 30 days against the message id and never an address. `--to` sends a copy to a tester an admin put on the site's list (`announcements testers list|create|delete`, at most 10); the function refuses any other address. The status and the tester list ride on the same `notificationsTestSend` operation, told apart by `op` in its input, and the test copy's footer links point at the site's home page with an address that says they do nothing. It refuses clearly when the issue has no entries, the postal address is missing, or the account has no verified email, and `--dry-run` runs every check and the render and mails nothing. Where the schema has only this plugin, the command asks `newsletterTestSend` as before. The console link of an issue is its draft editor, `<console>/announcements/<delivery id>`. They are for editors and admins and need `papyrus login` (not `--auth iam`, which has no account to mail).

### Postal address

Read at send time from SSM String parameters: `/papyrus/<siteId>/email/postal-address` first, else `/papyrus/email/postal-address`, cached five minutes. The functions may read exactly those two parameters. Neither, or a blank value, blocks issue sends and approval says so in `warnings`. The value is never stored in the repository, logged or put in a test. Tests use a placeholder.

### Operator notes

- Environment (all set by the plugin): `FUNCTION_ARN`, `SCHEDULER_ROLE_ARN`, `QUEUE_URL`, `CONTENT_ACTIONS_FUNCTION`, `PAPYRUS_GRAPHQL_ENDPOINT`, `NEWSLETTER_ACCOUNT_ID` (the site's tenant on the build, the sending account of the issue Deliveries; a site with no tenant on its build has none and the function refuses to make an issue until it does), plus those of the double opt-in. `SITE_URLS_JSON` (the site's `urls` block, when it has a `projection.json`), `LISTS_JSON` (which also carries a roundup's `issueType`, `archivePath` and `timezone`) and `THEME_JSON` are of any size, so they are not set on the function: the plugin writes them, with the same names and text, into the function bundle as `papyrus_environment.json`, and the function loads them into its environment at start (`papyrus_content/bundled_settings.py`). The notifications and image-service functions do the same, so no site's settings can take a function past Lambda's 4 KB environment cap.
- IAM: `newsletter` may create, update and delete schedules named `papyrus-nl-<siteId>-*`, pass the one scheduler role, send to the queue, read the two postal parameters, invoke `content-actions`, and call the AppSync fields of `NEWSLETTER_APPSYNC_FIELDS` (`sending.ts`: the Story and Item fields only; no list of a table, no delete). The send worker has the same fields, because it makes the archive Story. **The Announcement, Delivery, `announces` relation and attachment records are reached through the site's `content-actions` function** (the records door, `announcements/records_door.py`, field `recordsDoor`): model access is granted at the schema to Amplify functions (`allow.resource(contentActions)` in `functionGrants`), a plugin's Lambda cannot be named there, and an IAM field would reach the API while the models still refused it. The function and the worker may invoke `content-actions` (they already did, to publish the archive Story); the door runs only the authoring-client calls it lists, on only the four models and the indexes it lists. The worker may read and write the table, receive from and send to the queue, invoke `content-actions`, read the key parameter, send through the site identity and configuration set, and call `ses:GetAccount` (no resource-level form exists). The AppSync function may only invoke `newsletter`.
- To stop a send in progress, an admin calls `newsletterStopIssue`: the open attempt closes `refused` ("stopped by <admin>") so the issue is `stopped`, workers drop the remaining messages and the counts stay as they were.
- A message in the dead letter queue (`papyrus-newsletter-send-<siteId>-dlq`) is a batch that failed three times (a missing render, SES unreachable). The ledger makes it safe to redrive: addresses already handled are skipped.
- A `blocked` issue needs its cause fixed (create the postal address parameter, resume the site) and an admin to approve it again; approval accepts `blocked`.
- The records door adds one Lambda invocation to each record read or write. It is a seam for the Caducus move, which takes the records out of this plugin; `scripts/test-newsletter-plugin.ts` and `records_door_test.py` fail if the plugin is given an IAM field for a records model, if `content-actions` loses its schema grant or stops answering the door, or if the door opens a model or index outside its list.

### Known gaps

- Reserved concurrency 1 on an SQS-fed function can make Lambda poll while the function is busy; those throttled receives count toward the three before the dead letter queue. Watch the dead letter queue on the first large send; a larger `maxReceiveCount` or chaining messages (each message enqueues the next) removes the risk.
- The window is read by scanning the published item summaries (as the projector does); a very large site may want an index by publish time.
- Link paths assume a section's `base` equals its name. A section declared with another `base` would be linked wrongly in a draft (the editor fixes the link).
- The article list in the newsroom does not show issue types; the panel links to the editor by item id.
- `compliance.py` binds the unsubscribe story's `links`, `suppression` and `pause` calls to the sender's store and keys.

## Alerts: publish-triggered (PPY-d415c0)

Status: Built. An alert list sends one short email when a matching item is published. An alert is the email Delivery of the Story's Announcement, decided by the announce agent when the page goes live or the Story's rating changes (below).

### Configuration

```ts
newsletter: {
  // ...as above
  lists: [
    // Every published item, approved by an admin.
    { id: "all-alerts", name: "All alerts", description: "...", kind: "alert", approval: "admin" },
    // Items in either section, with a matching tag, of one type; OR within a field, AND across the fields present.
    {
      id: "rulings", name: "Rulings", description: "...", kind: "alert", approval: "none",
      rule: { sections: ["rulings", "notes"], tags: ["breaking"], types: ["article"] },
    },
  ],
}
```

`rule` is optional; absent or empty it matches every published item. Names compare without regard to case. A section is the item's section, a tag comes from the `tags` front matter, and a type is the item type. Items of any roundup list's `issueType` never raise an alert.

### How a publish reaches the newsletter

It does not (PPY-e3bb2b). A publish writes only its own records and invokes no other function. The two facts that start an Announcement, a Story's page going live and its rating changing, are changes to the Story's own record, and the Item change feed delivers them to the announce agent through the site's wake queue ([announcement-records.md](announcement-records.md), "Durable triggers").

### Alerts are Announcements (PPY-58d962)

An alert list is a list with cadence `each` in the list settings (`list_cadence/`). The newsletter function raises no alert: the `item-published` task, `alerts.py`, the alert issue (`kind: "alert"`), `instantAlerts` and the `ALERT#<listId>` / `ITEM#<lineageId>` rows are gone. The announce agent decides once for the Story: one Announcement, once-only key `story-published:<lineage>`, and one email Delivery whose `audience` is every every-item list that carries the Story at the list's bar (never under three stars). The alert's Markus body (the title as a link, the dek, the first paragraph of prose, a "Read it on <host>" link; `list_cadence/alert_text.py`) is the Delivery's words, a file in S3. Its first attempt is the Caducus `story.published` event ([notifications.md](notifications.md)). A reader on two lists gets one message. A translation is never announced.

The alert rows kept from before are converted, keys only, by `python -m papyrus_content.announcements.alert_conversion plan|run --newsletter-table <table> --list <alert list id> ...` (run with `PAPYRUS_TENANT_ID`, the sending account): each Story's rows become one Announcement and one email Delivery (`sent`, with the old issue's Markus body as its words; `withdrawn` when the alert never went), so the announce agent finds it and nothing alerts twice. `plan` and `run --dry-run` only read. Running it again changes nothing. The old alert issues stay in the newsletter table as history. Alarms to the operators are not Announcements: they stay plain Caducus events.

The roundup issues that were sent are converted the same way (PPY-1e75aa), by `python -m papyrus_content.announcements.issue_conversion plan|run|check --newsletter-table <table>` (run with `PAPYRUS_TENANT_ID`, the sending account; `run` also needs `--sends-frozen`). Each sent `ISSUE#` row becomes one Announcement (once-only key `roundup:<list>:<period>`, from the `ROUNDUP#<list>/PERIOD#<yyyy-ww>` row; `2026-47` is `2026-W47`; a manual issue is `roundup:<list>:issue-<id>`) and one `sent` email Delivery that keeps the send time, who approved it and when, the counts and the archive address. The words are files in S3 (the issue Story's Markus body, and the rendered `html` and `text` kept beside them); the `RENDER` attribute is not carried. The command only reads the newsletter table, so every send row, suppression row and consent record stays where it was. It refuses while an issue is `scheduled` or `sending`, `check` compares each Delivery's counts, state, approver and address with the issue's, and a second run changes nothing. Issues that were `draft`, `awaiting_approval` or `blocked` (written and never sent) are converted too, into a `ready` email Delivery with no approved version, under the same key (so the week's run finds it): the issue Story's title is the subject heading of its words and its Markus body the rest, a file in S3; an approval the old row held is not carried. The old issue Story stays as a draft Story. `stopped` and `cancelled` issues are listed and left. `check` also confirms each draft is a Delivery nobody has approved. Spec: `features_backend/announcements/roundup-issue-conversion.feature`.

## The newsroom Newsletter panel

Status: Built (PPY-4005de). Administration, Newsletter appears only when `custom.papyrusPlugins.newsletter` is in `amplify_outputs.json`; `?demo=1` shows it with fixture data (`lib/newsletter-fixture.ts`). Editors and admins open it; every operation is checked in AppSync and again in the function from the verified groups. It has no realtime subscription: it reloads after each action and on the Refresh button.

| Section | Who | What |
|---|---|---|
| Lists | editor, admin | confirmed, pending and unsubscribed per list, site totals (people, not memberships), and the suppressed count |
| Site status | editor sees, admin acts | a paused banner with the reason; admin **Resume sending** |
| Issues | editor, admin | filter by status; subject, list, status (word and mark), send time in the roundup list's time zone (UTC on hover), counts, the `note`, a blocked reason, and "edited since approval" for a scheduled issue. Links open the issue Item at `/newsroom/articles/<itemId>` and the archive page. **New draft** per roundup list. Unknown statuses (an alert kind may add its own) show as written; `awaiting_approval` is approved like a draft |
| Issue actions | | Preview (HTML in an iframe with `srcdoc` and `sandbox=""`, plain text in a `<pre>`), Test send (to your own address), and, admin only, **Approve for a time** (a `datetime-local` in the site zone, default the next whole hour), Cancel (scheduled), Stop (sending, with a confirm step). A missing postal address says an operator sets it in the site's AWS configuration |
| Delivery history | editor (masked), admin (full) | the ledger rows of one issue (result, queued and last event times, error code), paged, plus the recent events for that issue |
| Subscribers | admin | a paged table with list and status filters, **Export CSV** (confirmed and pending, with consent evidence, formulas neutralised by `lib/signup-csv.ts`), and erase by address with a confirm step |

### Operations added for the panel

All take AWSJSON `input` and return AWSJSON through `papyrus-newsletter-ops`, like the issue operations. Failures are `{ok:false, error, message}`.

| Operation | Kind | Groups | Input | Output |
|---|---|---|---|---|
| `newsletterOverview` | query | editor, admin | `{}` | `{ok, lists:[{id,name,kind,confirmed,pending,unsubscribed,timezone?}], totals, suppressed, paused, events}`; `events` are the last 100 (`type`, `at`, `issue?`, `list?`, `detail?`), never an address or subscriber id |
| `newsletterIssueDeliveries` | query | editor, admin | `{issueId, cursor?}` | `{ok, deliveries:[{address,status,at,eventAt?,error?}], cursor?}`; 100 a page; `r***@example.com` for editors, the address for admins, `(erased)` when the subscriber is gone |
| `newsletterSubscribers` | query | admin | `{listId?, status?, cursor?}` | `{ok, subscribers:[{email,status,lists,createdAt,confirmedAt?}], cursor?}` |
| `newsletterExport` | query | admin | `{cursor?}` | `{ok, rows, cursor?}`, 200 rows a page; the browser pages through and builds the CSV. No IP hashes, IPs or user agents |
| `newsletterErase` | mutation | admin | `{email}` | `{ok, removed}` |
| `newsletterResume` | mutation | admin | `{}` | `{ok, paused:false}` |

The Python actions are `panel_overview`, `panel_deliveries`, `panel_subscribers`, `panel_export`, `panel_erase` and `panel_resume` (`panel.py`); the internal `admin_erase` and `resume_sending` remain unauthenticated and are not reachable from AppSync.

### Counters

Counts are not scanned per request. Rows `COUNT#<listId>` / `COUNT` hold `confirmed`, `pending` and `unsubscribed` memberships; `COUNT#SITE` / `COUNT` holds the same three for profiles, `suppressed`, and `seeded` once a recount has run. `Store.save` adds the deltas in the same transaction as the membership rows (so signup, confirmation, list changes, unsubscribe, preference saves and the suppression-driven unsubscribe are all covered), and `records.put_suppression`, `delete_suppression` and `erase_subscriber` adjust the suppressed and membership counts next to their own writes. A test checks every transition against `recount`.

`recount` (an operator action: invoke the function with `{"action":"recount"}`; no AppSync operation) scans and rewrites every counter. The overview runs it by itself when `COUNT#SITE` is not `seeded`, so a site that had subscribers before this shipped is counted at first use. DynamoDB TTL deleting an expired pending row does not pass through code, so pending counts drift upward until the next recount.

### Known gaps

- The subscriber list and export scan the table (ledger rows included), a bounded window at a time. Fine to tens of thousands of subscribers; an index of profiles is the follow-up.
- Pending counts include rows past their 30 days until a recount.
- "Edited since approval" is read per scheduled issue (up to ten) after the list loads.
- The site time zone is the first roundup list's; a site with no roundup list uses the browser's zone.
