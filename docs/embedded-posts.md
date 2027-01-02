# Embedded X posts (`::tweet`)

A Story can show an X post as a card inside its text. An editor writes one line; the page shows the post's words, its author, its date and its pictures as part of the Story, and the reader's browser asks X for nothing.

## What an editor writes

On a line of its own:

```
::tweet{url="https://x.com/NASA/status/1445078208190291973"}
```

- The address is an `x.com` or `twitter.com` post address (`www.` and `mobile.` forms and `/statuses/` work too). Tracking such as `?s=20&t=...` and anything after the post id is dropped.
- `url` is the only attribute. Any other attribute, a missing `url`, or an address that is not an X post is refused at save with the error `tweet-attrs`, which says what to write.
- A `::tweet` line inside a code span or a code block is text, not an embed.
- The same post written twice is one embed.

The line works the same from the command line, the hosted MCP tools and the console: every route that saves a Story's text takes the snapshot.

## What a reader sees

A card in the Story's own flow: the author's picture, name and `@handle`, the post's words in their original language, any pictures from the post, the date, and one quiet "View on X" link to the post. It is a `<blockquote>` (inside a `<figure class="papyrus-tweet">`), styled by the site's theme through the `papyrus-tweet-*` classes; the engine ships no CSS of its own, so the site's design system owns the look. There is no script, no frame and no widget.

**Privacy.** The page makes no request to `x.com`, `twitter.com` or `twimg.com`. The only address of X on the card is the "View on X" link, which a reader opens on purpose. The avatar and the post's pictures are served from the site's own media.

## The snapshot

The card is drawn from a snapshot of the post stored with the Story.

1. When a Story is saved (every route), each `::tweet` that has no snapshot is fetched once from X's public syndication endpoint. It needs no key. It is not documented by X, but it is what X's own embed widget reads. oEmbed is not used: it answers with third-party HTML that loads X's script, so it cannot draw a static card.
2. The snapshot goes in the saved version's front matter under `tweets:`, keyed by post id: the author's name and handle, the text (cut to what the post shows, links written as their displayed address), the language, the date, the address and the pictures.
3. The avatar and the thumbnails are downloaded once and stored as the site's own media, with the image pipeline's renditions. The snapshot names the stored path, never an address on `twimg.com`. If the site has no media store where the save runs, the card has no pictures and the save says so.
4. The projector only reads the stored snapshot. Projecting never fetches.
5. A later version keeps the earlier version's snapshot: a save does not fetch a post again, and the card does not change under a published Story. Taking a post out of the text drops its snapshot from the next version.
6. To fetch again on purpose, see Refresh below.

## Through the site's own X account (optional)

X's public service can refuse a post, and it gives only the start of a long one. A site that has connected an X account ([announcements](announcements.md)) also has X's paid service, and a save uses it for exactly those two cases. Nothing has to be turned on, and a site with no connected account embeds posts as described above.

- **When it is used.** The free service is asked first. Its answer is used as it is, unless it refuses or marks the post as long. A post it calls deleted or protected is not asked for again.
- **What it costs.** X charges the site for each read, not for a page view: $0.005 for the post and up to $0.010 for its author (X's price list, 2026-12-23). A saved snapshot is kept by later versions, so a post is paid for once unless someone refreshes it.
- **The allowance.** The settings document's `embeddedPosts` holds the most a billing cycle may spend on these reads (`budget`, $1.00 unless the site changes it) and the two prices. It is apart from the announcement budget and the opportunity search budget. The most a read can cost is reserved before X is asked and is not given back when the read fails. When the allowance is used up, X is not asked, and the save goes on with its usual warning.
- **What stays private.** The announcements function makes the request, and the account's token never leaves it. A post from a protected account, or one withheld in any country, is refused even when the connected account may read it.
- **Where it runs.** On the saves a dedicated site's backend makes (the console, the hosted tools and a signed-in command line's refresh). A save made on a person's own machine has only the free service; `papyrus stories tweets refresh` then fetches the post on the site.

## When a post cannot be fetched

A deleted post, a protected account or an unreachable X stores nothing. The page shows a plain blockquote with the post's address and nothing from X, and the save carries the warning `tweet-unavailable` (it never blocks the save). Saving again tries again; so does `papyrus stories tweets refresh`.

The warning is in the save's own answer (`warnings`, each with a `code` and a `message`) for `stories save-revision`, `stories save-revision-from-files` and `stories tweets refresh`, on the command line and the hosted tools.

## A long post is cut short

A post longer than 280 characters comes from X's public service with only its start. The answer carries a mark (`note_tweet`) that names the full text by an id and does not hold it, and no service that works without a key gives the rest. A site with a connected X account gets the whole post (above). Without one Papyrus cannot save the whole of a long post, and it never hides that:

- The snapshot keeps the mark as `cutShort: true`, and the save warns `tweet-cut-short` with the address and the last words the card shows. Refreshing the post gives the same text and the same warning.
- A snapshot saved before the mark was kept is judged by its text: as long as X lets an ordinary post be (270 to 290 characters as X counts them) and stopping in the middle of a sentence. An ordinary post that long with no closing punctuation gets the warning too; it is a warning, never a refusal.

Take the embed out and link to the post in a sentence, or keep it only when the start stands on its own.

## Language

The card's own words ("View on X") follow the page's language: built in for English, Spanish (`es`, so `es-419` too) and Chinese (`zh`, so `zh-Hans` too), and a site can set its own wording with the interface string `tweet.view_on_x`, which wins.

### The post in the reader's language (PPY-558c0b)

When the post is in another language than the page (a Chinese post on an English page, an English post on a Spanish page), the card shows the post in the page's language first and the author's own words on request. The author's words in the snapshot are never changed; the translation sits beside them.

- **Where it is kept.** The snapshot's `translations` block, keyed by the page's language: `{text, sourceDigest, translatedBy: AI, model, at}`. `sourceDigest` is the hash of the snapshot's `text`: a refreshed post with new words hides the old translation until it is made again.
- **When it is made.** A save of the Story translates each embedded post that is in another language than the Story (`tweet_translation.translate_snapshots_in_front_matter`, called from `with_tweet_snapshots`). A translation run of the Story into another language (`localize/record.save`) adds the entry for that language for every post that is in neither language. A person-written translation (`import-translation`) makes none, and its page shows the post's own words. The model is the Story translation step's own client (`localize.models.ResponsesModels`, one block of kind `embedded-post`), so spend is priced and recorded like the rest.
- **What stays untouched.** @handles, #hashtags, links and emoji are masked before the model sees the text and put back after; an answer that lost or repeated one, or changed the emoji, is thrown away.
- **The model key.** The save asks for the key the way the hosted tools do: `OPENAI_API_KEY` in the process, else the SSM parameter named by `PAPYRUS_OPENAI_KEY_PARAMETER` (the tools function is given the name and the right to read it).
- **Fails soft.** No key, a refused call or a bad answer leaves the post as it is. The save is never refused or held; it logs `tweet-translation` and the save's warnings carry `tweet-translation-missing` (for `stories save-revision`, `stories tweets refresh`). Saving again tries again. `stories tweets refresh` adds the reason to the warning (no key, a key that could not be read, the model refused, an answer that lost a link, a timeout), never the key.
- **Not translated.** An unknown language (`und`, none), a post already in the page's language (compared by base language, so `zh` is `zh-Hans`), a post that is only links, handles, hashtags and emoji, a post over 1,500 characters, and a post with `translationHidden: true` in its snapshot (the per-post switch).
- **Cost guard.** At most 6 posts are translated by one save, and the call stops asking the model when its spend reaches $0.05; the rest are named in the warnings.
- **What a card reads.** `tweet_translation.localized_view(snapshot, page_language)` returns `showsTranslation`, `text`, `textLanguage`, `originalText`, `originalLanguage`, `translatedBy` and `model`. The card shows `text`; when `showsTranslation` is true it labels it "Translated by AI" and keeps `originalText` (with its own `lang`) in a closed `<details>`.

## Fact check

`[@tweet-<id>]` cites the embedded post (the id is the number at the end of the address). The post is a citation source without an entry in the front matter `citations`; its title, author, address and date come from the snapshot. The citation check reads the snapshot's text and never asks X, so a quote of the post must match the snapshot's words. It never reads the translation as the post's words: a quote that is found only in the AI translation fails with a finding that says so and asks for the original. The worklist lists the embedded posts under `embeddedPosts`, each with its address and text. The rules of `papyrus guide checks` ("Fact-check the citations") apply as for any source.

## Refresh

```
papyrus stories tweets refresh STORY [--post ID_OR_ADDRESS]
```

Fetches the Story's embedded posts again (all of them, or the one named) and saves the next version with the new snapshots. The flag is `--post` because the grammar reserves `--id` for the positional. A post that cannot be fetched again keeps the snapshot it had and is reported; nothing is saved when nothing changed. A Story with no `::tweet` is refused (`no-embedded-posts`), and a post the Story does not embed is refused (`unknown-post`). Use it when the post's text or pictures changed on X; the hosted tools run the same operation.

## A post filed as a Reference

When a Reference was filed from the same post's address (the canonical `x.com` or `twitter.com` form), a save that embeds the post links the Story to that Reference with the role `cited` and the citation key `tweet-<id>`, the same link `papyrus stories references link` makes (`uses_evidence`). The Reference is found by its intake item id (`reference_intake`'s `url-<hash>`), a key read, never a scan. A save never fails over this link. The card does not yet link to a public Reference page; that is site-side and not built.

## Where it lives

| Part | Code |
| --- | --- |
| Address, card, fallback, chrome words | `src/papyrus_content/markus_renderer/tweet.py`, `content_markup.py` |
| Translation of the post's text, `localized_view` | `src/papyrus_content/tweet_translation.py` |
| Snapshot, fetch, picture rehost | `src/papyrus_content/tweet_snapshot.py`, `tweet_rehost.py` |
| Read through the site's X account | `src/papyrus_content/tweet_connected_account.py` (asks), `announcements/x_post_read.py` (reads, in the announcements function) |
| Reference link | `src/papyrus_content/tweet_reference_links.py` |
| Error and warnings (`tweet-attrs`, `tweet-unavailable`, `tweet-cut-short`) | `src/papyrus_content/markus_renderer/derive.py`, `tweet.py` (`snapshot_warning`) |
| Fact-check source, `embeddedPosts` | `src/papyrus_content/story_citation_check.py` |
| Refresh | `story_operations.py` (`refresh_tweets`), `grammar/stories.py` |
| Specification | [embedded-posts.feature](../features_backend/stories/embedded-posts.feature) |

See also [Markus content markup](markus-content-markup.md#tweet) and the guide `papyrus guide write-story`.

## The card for a translated post

When a post is in another language than the page and a current translation is stored, the card shows the translation first (in a block with `lang` set to the page's language), a label "Translated by AI", and the author's own words in a closed `<details>` ("Show original"), each in its own `lang` block. It needs no script and loads nothing from X. The words come from the interface strings `tweet.translated_by_ai`, `tweet.show_original`, `tweet.hide_original` and `tweet.original`, which a site may override as it can `tweet.view_on_x`; English, Spanish and Chinese are built in. A post with no stored translation, or in the page's own language, is the card as before. The rules a site adds on top of its card styles are in `docs/examples/translated-embedded-post-card.css` (Machines on Machines tokens).
