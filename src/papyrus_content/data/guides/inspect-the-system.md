# Inspect the system

Read how the site is built, deployed and paid for. These four reads are for the site's admin group over the hosted tools, and run on the command line with whatever credentials you have. Anyone else is told to ask an admin.

Recent builds of the CMS, the reader and the staging site, with status and commit:

```
papyrus system deployments status --limit 5
```

What the site's AI work cost this day, week and month, whether runs are halted and why; a total that has calls with no price is marked partial:

```
papyrus system costs summary
papyrus system costs summary --period week --responsibility rating
```

Each corpus, its catalog file in storage and whether it matches the records, and the deployed configuration with the editorial settings and publish approval:

```
papyrus system corpora status
papyrus system config show
```

Rebuilding, projecting pages, backfills and copies are operator commands. They run only on the command line with AWS credentials (`papyrus --auth iam system ...`); `papyrus system --help` lists them and each answers `--help`.
