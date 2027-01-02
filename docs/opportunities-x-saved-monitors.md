# X Bookmarks and X Likes monitors

Run `x-bookmarks` and `x-likes` as separate instances in the existing Monitors
collector. Each has its usual cadence and checkpoint. Both respect the existing global
Monitors switch. Deployment alone does not start production collection while
that switch is off. A bounded operator run can validate the first scan before
any change to the production schedule. Saving or liking a
public post approves each public destination URL in the configured publication.
The canonical Reference intake deduplicates across both triggers and preserves
prior editorial decisions and star ratings. Only destination URLs cross into
the existing intake worker; selection, post bodies and authors do not become
discovery records.

For a connected account, **Allow bookmark and like reads** uses the existing
X connection flow to ask for `bookmark.read` and `like.read` alongside its
original scopes. Do not regenerate the app credentials. An expanded grant
must preserve the posting scopes and verify the same account before it replaces
the old stored grant. The existing connection Lambda refreshes the grant and
returns only destinations and pagination information to the collector, not
credentials. Each configured monitor must name that site's existing function
and numeric X account ID; only the consenting account is read.

Both sources share a bounded saved-post allowance in the existing spend ledger,
separate from manual Opportunities search. Confirm rates and the billing-cycle
boundary before enabling either monitor. No new schema, scheduler, or OAuth
flow. No post is sent to X.

The same X connection and read allowance also serve the X news monitor (news by Section, manual searches and personalized trends): [X news monitors](x-news-monitors.md).
