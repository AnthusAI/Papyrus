# Ideas

Turn recent References into story ideas and choose which ones become Stories. These steps find emerging leads among recent References; before you commit to a lead, check it against the whole archive with `papyrus stories coverage` (`papyrus guide find`), which is a separate question.

### Digest recent References and synthesize ideas
**Lane:** both in the code (`ideas` accepts a `papyrus login` (command line only) session); `generate-from-digest` needs a model key (`OPENAI_API_KEY`) and files the ideas it makes, with no `--dry-run`. Not run on the editor lane.

```sh
papyrus ideas write-digest --publication ai-ml-research --since 7d  # (command line only)
papyrus ideas generate-from-digest --publication ai-ml-research --since 7d --max 5  # (command line only)
```

Both group by section and Cyclotron label, not by concept cluster or Reference link, and `generate-from-digest` needs a model key, so an editor without one cannot run it. Until cluster-based idea generation exists, look at `references search` results and concept tags by hand.
