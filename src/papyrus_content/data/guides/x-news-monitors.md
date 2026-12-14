# Set up an X news monitor

An X news monitor files the stories X's news endpoint summarises as candidate References, through the usual monitor, router and Cyclotron path. It uses the site's existing X connection and the site's existing X read budget. The full description is `docs/x-news-monitors.md`.

## Pick the modes

- `sections`: one news search for each Section, built from the Section's own curation (its short title and core concepts). A Section with fewer recent References asks for more stories. Use it to fill in the thinner Sections.
- `searches`: queries you write.
- `trends`: the connected account's personalized trends; `--follow-with-news true` also searches news for each.

## Set the frequency and the window

Each mode has `--every-days` (default 7) and `--window-hours` (1 to 720; default the same number of days as the frequency). Weekly with the last seven days, or daily with the last day, or any other mix:

```
papyrus monitors x-news-configure --monitor news-mom --mode sections --every-days 7
papyrus monitors x-news-configure --monitor news-mom --mode searches --query "a search" --every-days 1 --window-hours 24
papyrus monitors x-news-status --monitor news-mom
```

A tick before a mode's interval has passed records `skipped: not due until <date>` and makes no call. A manual run ignores the interval:

```
papyrus monitors x-news-run --monitor news-mom --mode searches
```

Set up the monitor and the modes once (this writes unless `--dry-run`), then turn a mode off without losing its settings:

```
papyrus monitors x-news-configure --monitor news-mom --create-for-account 1234567890 --site-id example-site --mode sections --every-days 7
papyrus monitors x-news-configure --monitor news-mom --mode trends --off
```

## What it costs

Every call is counted against the site's X read budget before it is made; a call that would pass it is not made and the run says why. Prices are settings; X lists no price for news search yet, so the first run's cost needs checking against the invoice. If X refuses personalized trends, the run says X's reason; nothing replaces the call.

## What a story looks like

The Reference is titled with the headline, addressed by the story's oldest post, and carries Grok's summary, X's disclaimer and the post ids. It is an X/Grok summary, never our reporting: say so when you cite it.
