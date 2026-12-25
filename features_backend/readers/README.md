# Readers: subscribing, steering and proposals

This is what a reader of a publication can do: subscribe to lists, choose how often they hear from the site, vote, rate, comment and submit, and see proposals. Editors and moderators decide what the public sees. Every reader action is limited per reader, and no identity reaches analytics.

Documentation: [Reader steering](../../docs/reader-steering.md), [Notifications](../../docs/notifications.md), [Newsletter](../../docs/newsletter.md), [Region-aware consent](../../docs/region-aware-consent.md), [Steering and relevance](../../docs/steering-and-relevance.md)

## A signed-in reader steers

Votes, ratings, flags and comments from a reader with a public handle are the first signal of what readers want.

- [A signed-in reader has an identity, a handle, votes and ratings](reader-steering.feature)
- [Vote and flag on any subject type](reader-subject-votes.feature)
- [A public handle is the only name the public sees](public-handle.feature)
- [Public comments are a steering signal](reader-comments.feature)
- [Moderate reader submissions and comments after the fact](reader-moderation.feature)

## Proposals

Proposals are changes to the map that AI or readers file and editors decide.

- [Every site has the Proposals queue](proposals-core.feature)
- [AI proposes changes to the map](proposals.feature)
- [Editors steer proposals beyond approving and declining](proposals-editor.feature)
- [Operators file AI proposals through IAM](proposals-operator.feature)
- [A site publishes its proposals only when it opts in](proposals-publication.feature)

## Subscribing

A visitor gives an address, confirms it, and is subscribed.

- [An anonymous visitor signs up with an email address](signup-plugin.feature)
- [A newsletter address is subscribed only after it confirms](newsletter-double-opt-in.feature)
- [Readers subscribe on the site and manage notifications through Caducus](notifications-public-audience.feature)
- [Notification pages for readers, on the site](notifications-reader-pages.feature)
- [Subscribers and consent live in notifications](notifications-subscriber-migration.feature)

## Choosing what to receive

The reader decides cadence, lists and whether to stay.

- [A reader chooses their lists and consent is never assumed](subscription-preferences.feature)
- [A reader may hold any of a site's lists, the weekly and the daily together](independent-lists.feature)
- [Unsubscribe, preferences and suppression](newsletter-unsubscribe.feature)

## What is mailed

The site's notifications function and the weekly roundup send under the site's identity.

- [The notifications function mails the site's own readers](notifications-function.feature)
- [Notifications send as the site, through the newsletter's identity](notifications-site-identity.feature)
- [Newsletter emails carry the site's branding](newsletter-email-branding.feature)
- [The weekly roundup is mailed only after an admin approves it](newsletter-roundup.feature)
- [The roundup inserter chooses what goes in](newsletter-roundup-inserter.feature)
- [Links in a newsletter slot](newsletter-slot-links.feature)

## Periods and empty issues

Periodic lists key their issues to their own period.

- [A periodic issue belongs to the list's own period](period-keys.feature)
- [An empty period sends nothing and says so](empty-period.feature)

## Privacy, consent and analytics

What the site measures and shows about readers.

- [Google Analytics never receives a reader's identity](analytics-events.feature)
- [Subscription and notification analytics events](notifications-analytics.feature)
- [The cookie notice is shown only where a visitor's region needs it](region-aware-consent.feature)
- [The Alexa skill's privacy policy and terms pages](alexa-privacy-pages.feature)

## Not yet placed in the reading order

Added by scripts/generate_feature_chapters.py. Move each entry into the group it belongs to, and say in your own words what it specifies.

<!-- generated:chapter-features -->
- [Reader proposals run on the caller's own sign-in from the command line and the hosted tools](parity-a11.feature)
- [Reader proposal holds, vote exclusions, alerts and the feedback export run on the caller's own sign-in](parity-a12.feature)
<!-- /generated:chapter-features -->
