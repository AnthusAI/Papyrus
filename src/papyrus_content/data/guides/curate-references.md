# Curate References

Find a Reference, read its current version-id and revision, then accept, reject or rate it.

Search for candidates and open one:

```
papyrus references search "climate bill" --limit 10
papyrus references show ref-123
```

`show` prints the `--version-id` and `--revision` to quote. Run the decision with papyrus_write:

```
papyrus references approve ref-123 --version-id v-9 --revision 2026-12-07T10:00:00Z --note "Primary source"
papyrus references reject ref-123 --version-id v-9 --revision 2026-12-07T10:00:00Z --note "Off topic"
papyrus references set-rating ref-123 --version-id v-9 --revision 2026-12-07T10:00:00Z --stars 4
```

A rejection needs a `--note`. After a decision the Reference has a new version, so run `show` again before the next write.
