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

Sections: list them, read one, add one, and change one. A new section starts hidden, so it changes nothing a reader sees until someone turns it on, and `update` with `--enabled` turns it on (`--enabled=false` hides it again). `update` also sets the section's mission, policy, assignment guidance and kill criteria as text (`--editorial-mission`, `--editorial-policy`, `--assignment-guidance`, `--kill-criteria`; the command line also reads them from files with `--editorial-policy-file` and the like). A section's core concepts are the Concepts every agent working in it knows: list them, add one (`--create` makes the Concept when no Concept has the name) and remove one:

```
papyrus knowledge sections list
papyrus knowledge sections show security
papyrus knowledge sections create trust --title "Trust" --editorial-mission "Cover how newsrooms earn trust." --editorial-policy "Name every source."
papyrus knowledge sections update --id trust --enabled
papyrus knowledge sections update --id trust --editorial-policy "Name every source and link it." --dry-run
papyrus knowledge sections list-concepts --section trust
papyrus knowledge sections link-concept --section trust --concept city-council --note "The local council."
papyrus knowledge sections unlink-concept --section trust --concept city-council
```

Merging a duplicate Concept into another, and changing a Concept's kind, run on an editor's sign-in, a person's or an agent's in that session, on the command line and on the hosted tools: `papyrus knowledge concepts merge DUPLICATE --into KEY --revision R` and `papyrus knowledge concepts change-kind CONCEPT --kind KIND`. AWS credentials (`papyrus --auth iam ...`) do the same write directly.
