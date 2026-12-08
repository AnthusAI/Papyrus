# Check a draft

Check draft text against the site's guideline files and its editorial policies before saving it. Give the draft as the body (on the command line `--body-file PATH`, or `-` for standard input).

Rules a program can decide (listed words, patterns, lengths) are checked without a model. A rule that needs judgement is listed as not checked offline. The site's guidelines always apply; add a section's with `--section`:

```
papyrus guidelines check-draft --section news
```

The editorial checks use the site's policies and may take a while. `--story` names the Story the draft revises, so its own saved versions are not counted as other Stories:

```
papyrus guidelines run-editorial-checks --story story-1
```

Ask for rewrite options for one finding by its id, or for a passage of the draft. Nothing is edited:

```
papyrus guidelines suggest-rewrite --finding-id f-3 --note "shorter"
```

After saving a version, check it and read its findings:

```
papyrus guidelines check-version story-1-v2
```
