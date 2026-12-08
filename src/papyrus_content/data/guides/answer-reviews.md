# Answer review requests

List the review requests about a record, read one, then answer it.

```
papyrus reviews list --subject-type Story --subject-id story-1 --state open
papyrus reviews show review-5
```

`show` prints the request's `--revision`. Answer with papyrus_write, quoting it:

```
papyrus reviews answer review-5 --revision 2026-12-07T10:00:00Z --decision approve --feedback "Ready"
```

`--feedback` explains the decision to the requester and `--steer` gives guidance for later work. If the request changed since you read it, the answer is refused as a stale revision; run `show` again.
