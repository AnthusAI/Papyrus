# Curate References

Add a source, find a Reference, read what was captured, read its current version-id and revision, then accept, reject, rate, file or tag it.

Add a source by its address. It is approved at once and never waits in the queue; the answer says it was added by hand. `--stars` (1 to 5) and `--section` are optional and are applied in the same command. The command returns as soon as the Reference is recorded; its text capture, preview and prediction continue on the site, and `references show` prints their progress:

```
papyrus references add https://example.org/report --title "City budget report" --rationale "Primary source for the budget story" --stars 4 --section security
```

Search for candidates and open one:

```
papyrus references search "climate bill" --limit 10
papyrus references show ref-123
papyrus references read-text ref-123 --length 5000
```

`read-text` prints a slice of the captured text with its total length and the offset to read next (`--offset`). `show` prints the `--version-id` and `--revision` to quote. Run the decision with papyrus_write:

```
papyrus references approve ref-123 --version-id v-9 --revision 2026-12-07T10:00:00Z --note "Primary source"
papyrus references reject ref-123 --version-id v-9 --revision 2026-12-07T10:00:00Z --note "Off topic" --reason-code out_of_scope
papyrus references set-rating ref-123 --version-id v-9 --revision 2026-12-07T10:00:00Z --stars 4
papyrus references clear-rating ref-123 --version-id v-9 --revision 2026-12-07T10:00:00Z
```

A rejection needs a `--note`. A rating approves the Reference: a star on a pending, rejected or archived Reference accepts it as the person who rated, a star on an acceptance the router or an agent made confirms it as theirs and keeps its section, and a person's own acceptance is left as it was; `clear-rating` never changes the status. A person's rejection wins over an agent's star: a star from an agent on the hosted tools is saved but leaves a Reference a person rejected rejected. `papyrus guide ratings` has every rating rule, Stories included. After a decision the Reference has a new version, so run `show` again before the next write.

File an accepted Reference in a section, and tag it with a Concept that already exists:

```
papyrus references set-section ref-123 --version-id v-9 --revision 2026-12-07T10:00:00Z --section security
papyrus references link-concept ref-123 --concept "city council"
papyrus references unlink-concept ref-123 --concept "city council" --note "Not about the council"
```

`link-concept` never creates a Concept: find one with `papyrus knowledge concepts search`. `unlink-concept` rejects the tag, so it records who removed it and why.
