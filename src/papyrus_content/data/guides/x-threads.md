# Write and schedule an X thread for a Story

A person can write a multi-post X thread for a Story by hand, before the Story publishes, and choose when it goes out. It is the Story's one X announcement, and the machine never drafts a thread. This guide is the whole flow in the newsroom console and on the command line. The overview of announcements in general is `papyrus guide announcements`.

## Who may do it

Only a person can start a thread, schedule it, or change the announcement settings. An agent is refused as `human_required` for `start-thread`, `schedule` and `update-settings`; ask a person to run them. Reading (`show-thread`, `preview-delivery`) and saving a draft with `save-thread` are not person-only, and an agent's save is laid over what a person pinned.

## In the console

Save the article first. In the Story editor, the "X announcement" panel then offers "Write the X thread", or "Write the X thread instead" when an automatic single post is waiting (the thread replaces it). It opens the thread editor: write the posts, attach the article's illustrations with their alt text, reorder, preview the whole thread with its cost, and set the send time.

## On the command line

Start the thread. This creates the Story's X Delivery as a draft thread made by you:

```
papyrus announcements start-thread slow-water
```

Print the posts as a YAML document (redirect the output into `thread.yaml` in your shell to edit it):

```
papyrus announcements show-thread delivery-9
```

Edit the file, then save it as the next version (on the hosted tools the document is the body of the call instead of `--body-file`). `--replaces` is the `version` you read; a stale one is refused:

```sh
papyrus announcements save-thread delivery-9 --replaces 1 --body-file thread.yaml
```

Look at it as X will show it, with its weight and cost, then set the release time:

```
papyrus announcements preview-delivery delivery-9
papyrus announcements schedule delivery-9 --at "2026-12-14 09:00" --zone America/New_York
```

`start-thread` with no body creates only the post that carries the Story's link; give it a body of posts (`--body-file`) to save them in one step. A Story that already has a thread draft is edited with `show-thread` and `save-thread`, not started again.

## The document

`show-thread` prints this; `save-thread` reads the `posts` and ignores the rest. A post has `text`, a `kind` (`lead`, `illustration`, `summary` or `link`) and a `picture` or null.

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

## The rules `save-thread` enforces

It is refused, with every problem in words and nothing saved, unless:

- there are at least two posts;
- the Story's link appears once, in the last post only;
- every picture is one of the Story's published illustrations (a light and a dark version are one illustration), has alt text (at most 1000 characters) and is used once;
- every post fits X's weight limit (280).

Posts may be added, removed and reordered, and pictures attached, replaced or removed.

## One announcement for each Story

A Story has one Announcement and one live X Delivery, never two. A thread replaces an automatic single post that has not gone out, so exactly one post goes out. A Story already announced on X, or whose announcement was withdrawn, is refused in words, because a thread would be a second announcement. With no hand-written thread, the automation sends its usual single post under the site's rules.

## When it goes out

The thread is released when the Story publishes, at the time `schedule` gives it, whatever the Story's star rating, under the publication's review setting (`papyrus announcements show-review`): `soft` lets it go at its lock time unless a person stops it, `hard` waits for a person's release. A thread that does not meet the rules when the Story publishes stays a draft and says why; nothing else is announced in its place. Nothing is sent while the announcement mode is off, and a dry run sends nothing.

## Is it available, and what pictures cost

Threads need a deployed Caducus that can post them. The site's X status reports this as the capability `articleThreads`, true only when the deployed Caducus has `THREAD_SUPPORTED`. No `papyrus` command prints it today (neither `show-settings` nor `show-budget` does); the newsroom's X status does. When it is false, the thread is blocked at the handoff with the words "the installed Caducus release cannot post a thread, so nothing was sent".

Each picture is a media upload that X charges for. The price is `prices.mediaUpload` in the announcement settings, set by a person with `update-settings`. A thread with pictures and no `mediaUpload` price is blocked at the handoff and the answer names the missing price; `preview-delivery` shows the same as `missing`. Save the price with the rest of the price list, which is the whole `prices` record:

```sh
papyrus announcements show-settings
papyrus announcements check-settings --body-file settings.yaml
papyrus announcements update-settings --body-file settings.yaml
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
