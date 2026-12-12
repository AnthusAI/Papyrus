# Curate knowledge

Review the Concepts, topic clusters and relations the extractors proposed, find Concepts, and keep the site's sections.

List what is waiting, then read the evidence for one proposal:

```
papyrus knowledge proposals list
papyrus knowledge proposals show concept:person--ada-lovelace
```

A proposal is named `concept:<node key>`, `relation:<relation id>` or `cluster:<proposal id>`. `show` prints its `revision` and the evidence: how many mentions are confirmed, and which Stories and References mention it. Decide with papyrus_write, quoting the revision:

```
papyrus knowledge proposals approve concept:person--ada-lovelace --revision 2026-12-07T10:00:00Z
papyrus knowledge proposals reject concept:person--ada-lovelace --revision 2026-12-07T10:00:00Z --reason "Not a person the site covers"
papyrus knowledge proposals approve cluster:cluster-1 --revision 2026-12-07T10:00:00Z --name "School funding"
```

A proposal that changed since you read it is refused as a stale revision: run `show` again. An agent's decision is recorded as `ai`. Approving a Concept also confirms the mentions found for it. `papyrus knowledge concepts adopt` is the same decision for a Concept named by its node key.

Find Concepts and the ones near a Concept:

```
papyrus knowledge concepts search "city council"
papyrus knowledge related list city-council
papyrus knowledge relations list --concept city-council
```

Sections: list them, read one, and add one. A new section starts hidden, so it changes nothing a reader sees until someone turns it on:

```
papyrus knowledge sections list
papyrus knowledge sections show security
papyrus knowledge sections create trust --title "Trust" --editorial-mission "Cover how newsrooms earn trust." --editorial-policy "Name every source."
```

Merging a duplicate Concept into another needs operator credentials, so it is a command-line command: `papyrus --auth iam knowledge concepts merge DUPLICATE --into KEY --revision R` (command line only).
