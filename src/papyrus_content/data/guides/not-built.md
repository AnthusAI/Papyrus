# Not authorized, not built yet

What the command line does not do yet, what to do today instead, and the board issue that tracks it.

Honest rough edges. Board story **PPY-b3032b** ("Editor-session rough edges from the Lamar Roman case") tracks the numbered items. Whoever builds one updates the recipe above and removes it from this list; the drift test fails if a flag changes.

| Rough edge | Today | Board |
| --- | --- | --- |
| `make-catalog` output accepted as is; `prepare-catalog` signed in | Hand-edit the catalog; skip `prepare-catalog` | PPY-b3032b (2) |
| Longer default timeout or may-have-completed reporting | `PAPYRUS_GRAPHQL_TIMEOUT_SECONDS=300` and re-run | PPY-b3032b (3) |
| `references suggest-links` for editors; concept search without a local key | Operator only (`stories links suggest` and `concepts related` cover editors; free-text `concepts search` needs `OPENAI_API_KEY` in the shell) | PPY-b3032b (4) |
| Searching `knowledge proposals list` | Lists by status, no search; use `knowledge concepts search --list` | PPY-b3032b (5) |
| Story-to-Story link in one command (relation plus the inline hyperlink in the copy) | `stories related link` stores only the relation; add the hyperlink in a new draft version by hand | PPY-55814e |
| Source kind (`Reference.type`) and same-story grouping | Only `references related link` with `related_to`, `cites`, `supports`, `contradicts` | PPY-b3032b (7), PPY-0cd359 |
| `ideas write-digest` groups by concept cluster or Reference link | Groups by section and label | PPY-b3032b (9) |
| Editors updating relations | Editors can create relations, never update or remove them | PPY-b3032b |
