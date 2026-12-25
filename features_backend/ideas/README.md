# Ideas: from References to story ideas

The newsroom turns what its monitors and editors bring in into story ideas. Each idea is a content item at the idea stage that editors can select, assign or spike. These specs describe how ideas are generated, what each must say beyond its source, how duplicates and trends are handled, and which ideas an editor agent picks.

Documentation: [Idea pipeline](../../docs/idea-pipeline.md), [Choosing which ideas become Stories](../../docs/idea-selection.md), [Idea context packs](../../docs/idea-context-packs.md), [Sources and monitoring](../../docs/sources-and-monitoring.md), [Knowledge snapshot](../../docs/knowledge-snapshot.md)

## An idea is an Item at the idea stage

This group covers what an idea is and how it moves.

- [Generated story ideas are Items at the idea stage](idea-items.feature)
- [The Idea lifecycle is data that agents read](idea-lifecycle.feature)

## The pipeline turns References into ideas

The daily path reads recent References and proposes ideas from them.

- [The idea pipeline turns recent References into private story ideas](idea-pipeline.feature)
- [A site writes about the items its monitors find](idea-monitor-stories.feature)
- [On a site with thousands of References one run reads what editors worked on](idea-run-large-site.feature)
- [Context packs from the newsroom's own activity, with no repeat without new evidence](idea-context-packs.feature)
- [Read today's story leads](story-lead-reads.feature)

## An idea must say more than its source

Ideas are filed only when they add something an editor cannot get from the source.

- [An idea is more than a summary of its Reference](idea-more-than-summary.feature)
- [A pack idea joins its References and says something they do not](idea-more-than-summary-packs.feature)
- [A site sets its own idea rules](idea-site-rules.feature)
- [The idea standard is replayed on a site's accepted References](idea-standard-replay.feature)

## Duplicates and excluded sources are dropped

Each site decides what counts as a repeat and which hosts to avoid.

- [Each site learns its own cut for near-duplicate ideas](idea-duplicate-cut.feature)
- [A site can name source hosts its AI drafts never cite](idea-excluded-source-hosts.feature)

## Cited Trends draft stories from the knowledge snapshot

Trend stories come from the weekly snapshot and need real news and new evidence.

- [The idea pipeline drafts trend stories from the weekly knowledge snapshot](idea-trend-stories.feature)
- [Cited Trends pick news, not volume](idea-trend-quality.feature)
- [Cited Trends choose how far back to look from the data](idea-trend-windows.feature)
- [Cited Trends draft the same subject again only on materially new evidence](idea-trend-evidence.feature)
- [Cited Trends can run daily or on demand](idea-trend-daily.feature)

## The editor agent selects the best ideas

- [The editor agent picks only the best ideas under a rate limit](idea-selection.feature)

## Not yet placed in the reading order

Added by scripts/generate_feature_chapters.py. Move each entry into the group it belongs to, and say in your own words what it specifies.

<!-- generated:chapter-features -->
- [Edition planning, dispatch and purge and the idea decision export run from the command line and the hosted tools on the caller's own sign-in](parity-A09.feature)
<!-- /generated:chapter-features -->
