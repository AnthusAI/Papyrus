# Write and schedule an X thread for a Story

A person can write a multi-post X thread for a Story by hand, before the Story publishes, and choose when it goes out. It is the Story's one X announcement, and the machine never drafts a thread. This guide is the whole flow in the newsroom console and on the command line. The overview of announcements in general is `papyrus guide announcements`.

## Who may do it

A person, or an agent acting for the signed-in person, can start a thread, edit it, save it, preview it and schedule it (`threads create`, `threads show`, `threads save-revision`, `deliveries preview`, `schedule`). Name the agent with `--agent NAME` on `threads create`, `threads save-revision` and `schedule`: the change is recorded as `{person} via cli (NAME)`. An agent with no signed-in person behind it is refused as `human_required`. Only a person changes the announcement settings (`settings update`, with the prices, the budget and the review policy); an agent is refused. Review still governs release: under `soft` a scheduled thread goes at its lock time unless a person stops it, and under `hard` it waits for a person's release. An agent's save replaces what an agent or `threads create` wrote (the link post `threads create` begins with is nobody's pin) and keeps what a person pinned word for word; the thread as it would be saved is the one checked.

## In the console

Save the article first. In the Story editor, the "X announcement" panel then offers "Write the X thread", or "Write the X thread instead" when an automatic single post is waiting (the thread replaces it). It opens the thread editor: write the posts, attach the article's illustrations with their alt text, reorder, preview the whole thread with its cost, and set the send time.

## On the command line

Start the thread. This creates the Story's X Delivery as a draft thread made by you:

```
papyrus announcements threads create slow-water
```

Print the posts as a YAML document (redirect the output into `thread.yaml` in your shell to edit it):

```
papyrus announcements threads show delivery-9
```

Edit the file, then save it as the next version (on the hosted tools the document is the body of the call instead of `--body-file`). `--replaces` is the `version` you read; a stale one is refused:

```sh
papyrus announcements threads save-revision delivery-9 --replaces 1 --body-file thread.yaml
```

Look at it as X will show it, with its weight and cost, then set the release time:

```
papyrus announcements deliveries preview delivery-9
papyrus announcements schedule delivery-9 --at "2026-12-14 09:00" --zone America/New_York
```

`threads create` with no body creates only the post that carries the Story's link; give it a body of posts (`--body-file`) to save them in one step. A Story that already has a thread draft is edited with `threads show` and `threads save-revision`, not started again.

## A person and a writing agent together

A person can hand the whole thread to a writing agent: it starts the thread, writes and saves the posts, previews them and schedules the time. The person keeps the settings and the release. The hand-off:

1. The person asks for the thread ("Write the X thread for slow-water, to go at 9 on Monday").
2. The agent, signed in as that person, starts the thread, reads, edits and saves it, then schedules it:

```sh
papyrus announcements threads create slow-water --agent Claude
papyrus announcements threads show delivery-9
papyrus announcements threads save-revision delivery-9 --replaces 1 --body-file thread.yaml --agent Claude
papyrus announcements deliveries preview delivery-9
papyrus announcements schedule delivery-9 --at "2026-12-14 09:00" --zone America/New_York --agent Claude
```

   `threads create` prints the new Delivery's id ("Delivery id: ...", and `id` in the result): it is the `<delivery>` the other commands take. `stories list` prints the same id later. A Story has one announcement, so `threads create` is refused for a Story already announced on X or whose announcement was withdrawn; edit the thread it already has instead. The agent writes every post, the lead first, and puts the Story's link (`link` in what `threads show` prints: the Story's published canonical address, the one its page names as canonical) in the last post only; it may replace the link post the thread started with. It uses only the Story's illustrations (listed under `illustrations`: the cover first, then each figure, a light and a dark version as one). `threads create`, `threads save-revision` and `schedule` record the person as `{person} via cli (Claude)`. A thread for a Story that is already published has no publish left to release it: it is ready at its first save that meets every rule (two or more posts that pass every check), under the publication's review, at the time `schedule` gave it. Until then `threads create` and `threads save-revision` say it waits for its first complete save.
3. Whether the thread goes out is still the publication's review. Under `soft` it goes at its lock time unless a person stops it (`withdraw`) or edits it; under `hard` it waits for a person's release. The person can read the preview, change the time or stop it at any point. Changing the settings (prices, budget, review policy) stays with a person.

## The document

`threads show` prints this; `threads save-revision` reads the `posts` and ignores the rest. A post has `text`, a `kind` (`lead`, `illustration`, `summary` or `link`) and a `picture` or null.

```
delivery: delivery-9
version: 1
link: https://news.example/article/slow-water/?utm_source=x&utm_medium=social&utm_campaign=announcement
posts:
- text: Slow water shapes stone. Here is how.
  kind: lead
  picture: null
- text: A channel forms where the first drops run.
  kind: illustration
  picture:
    source: assets/slow-water/channel.png
    sourceDark: assets/slow-water/channel.dark.png
    alt: A thin channel of water running down a pale rock face
    caption: The first channel
- text: 'Read the full story: https://news.example/article/slow-water/?utm_source=x&utm_medium=social&utm_campaign=announcement'
  kind: link
  picture: null
illustrations:
- source: assets/slow-water/channel.png
  sourceDark: assets/slow-water/channel.dark.png
  alt: A thin channel of water running down a pale rock face
  caption: The first channel
  usedByPost: 2
```

## The rules `threads save-revision` enforces

It is refused, with every problem in words and nothing saved, unless:

- there are at least two posts;
- the Story's link appears once, in the last post only, and is the Story's published canonical address (`link` in what `threads show` prints; a thread that carries another address is corrected by saving this one);
- every picture is one of the Story's published illustrations (a light and a dark version are one illustration), has alt text (at most 1000 characters) and is used once;
- every post fits X's weight limit (280).

Posts may be added, removed and reordered, and pictures attached, replaced or removed. The thread checked is the one that would be saved, after a person's pinned posts are kept, so an agent's save that a pinned post would break is refused, naming the post. A save against a version that is no longer the newest is refused as `stale_version`: read the thread again.

## One announcement for each Story

A Story has one Announcement and one live X Delivery, never two. A thread replaces an automatic single post that has not gone out, so exactly one post goes out. A Story already announced on X, or whose announcement was withdrawn, is refused in words, because a thread would be a second announcement. With no hand-written thread, the automation sends its usual single post under the site's rules.

## When it goes out

The thread is released when the Story publishes, at the time `schedule` gives it, whatever the Story's star rating, under the publication's review setting (`papyrus announcements review show`): `soft` lets it go at its lock time unless a person stops it, `hard` waits for a person's release. A thread that does not meet the rules when the Story publishes stays a draft and says why; nothing else is announced in its place. Nothing is sent while the announcement mode is off, and a dry run sends nothing.

## Is it available, and what pictures cost

Threads need a deployed Caducus that can post them. The site's X status reports this as the capability `articleThreads`, true only when the deployed Caducus has `THREAD_SUPPORTED`. `papyrus announcements settings show` prints it under `connection.capabilities`, beside `nativeImageUpload`; the newsroom's X status shows the same. When it is false, the thread is blocked at the handoff with the words "the installed Caducus release cannot post a thread, so nothing was sent".

Each picture is a media upload that X charges for. The price is `prices.mediaUpload` in the announcement settings, set by a person with `settings update`. A thread with pictures and no `mediaUpload` price is blocked at the handoff and the answer names the missing price; `deliveries preview` shows the same as `missing`. Save the price with the rest of the price list, which is the whole `prices` record:

```sh
papyrus announcements settings show
papyrus announcements settings check --body-file settings.yaml
papyrus announcements settings update --body-file settings.yaml
```

```
prices:
  createPost: 0.015
  createPostWithUrl: 0.2
  deletePost: 0.01
  readPost: 0.005
  mediaUpload: 0.01
  asOf: "2026-12-10"
```
