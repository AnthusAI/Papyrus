# Inspect the system

Read how the site is built, deployed and paid for. These four reads are for the site's admin group over the hosted tools, and run on the command line with whatever credentials you have. Anyone else is told to ask an admin.

Recent builds of the CMS, the reader and the staging site, with status and commit:

```
papyrus system deployments show --limit 5
```

What the site's AI work cost this day, week and month, whether runs are halted and why; a total that has calls with no price is marked partial:

```
papyrus system costs show
papyrus system costs show --period week --responsibility rating
```

Each corpus, its catalog file in storage and whether it matches the records, and the deployed configuration with the editorial settings and publish approval:

```
papyrus system corpora show
papyrus system config show
```

A newsroom can be on **write hold** while it is moved to another account (`papyrus system newsroom hold on` (command line only)). While it is held, every write to its tables and buckets is refused, from any tool, with the plain message `This newsroom is on hold for a move. Reading works; saving is refused until the hold is lifted.`, and the console shows a banner; reading and the public pages work. Do not retry such a write or look for another route to it, and do not lift a hold you did not put on: tell the person moving the site. `papyrus system newsroom hold status --outputs stack:<backend root stack> --profile <profile> --expect-account <account>` (command line only) says whether the newsroom is held and since when; it needs an AWS profile for the site's account, not a site sign-in.

Rebuilding, projecting pages, backfills and copies are operator commands. They run only on the command line with AWS credentials (`papyrus --auth iam system ...`); `papyrus system --help` lists them and each answers `--help`.
