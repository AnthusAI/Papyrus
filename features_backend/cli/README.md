# The papyrus command line

The `papyrus` command is how people and AI agents work on a newsroom from a terminal. It signs in as the person using it, picks a site, and runs the same groups and verbs against a local pod or a deployed site. Every command says honestly what it did and what to type next.

Documentation: [Operator CLI](../../docs/operator-cli.md), [CLI login](../../docs/cli-login.md), [Operating without an AWS login](../../docs/operating-without-aws.md), [Console links](../../docs/console-links.md)
Guide: `papyrus guide getting-started`

## One command, one grammar

The shape of the command: the same groups everywhere, learnable from the command itself.

- [One papyrus command works the same against a local pod and a cloud site](operator-cli.feature)
- [An agent can learn the CLI from its guides and help](agent-cli-guide.feature)
- [Asking any command for help never runs it](cli-help-never-runs.feature)
- [The workflow guides teach the whole job and the help carries the rules](workflow-guides-and-rating-rules.feature)
- [The command line runs the papyrus grammar](cli-grammar-front-end.feature)

## Signing in

A person signs in once, by site name, and stays signed in to many sites.

- [Sign in to the CLI once with Google](cli-user-auth.feature)
- [The first-run messages say what to type](cli-first-run-messages.feature)
- [The CLI signs in on the client its site names](cli-login-client.feature)
- [Sign in to many sites from one CLI](cli-multi-site-login.feature)
- [Sign in from a machine with no browser](cli-remote-login.feature)
- [A remote login is enrolled with Prospectus](cli-enrollment.feature)

## Choosing a site and the signed-in lane

Commands run as the signed-in person, from any directory, and never pick AWS credentials on their own.

- [Pick a signed-in site and run any command from any directory](cli-site-selection.feature)
- [The CLI runs as the signed-in person by default](cli-signed-in-default.feature)
- [Picture work runs on a sign-in, never with AWS credentials](picture-work-needs-sign-in.feature)
- [Sign-in, pods, system analysis, accounts and the design system on the grammar](cli-operator-session-grammar.feature)

## Reading and editing as the signed-in person

Read and write commands that work from a signed-in session, with ids that carry from one command to the next.

- [Read References, Stories and Assignments with the site's own ids](cli-reads-signed-in.feature)
- [Story commands answer with what happened and name the right person](story-cli-edges.feature)
- [Save a version as yourself and read an assignment's direction](cli-signed-in-gaps.feature)
- [Pull a Story's stored text with export-files](stories-pull.feature)
- [Manage concepts as a signed-in editor](cli-concepts-signed-in.feature)
- [An agent accepts, rejects and rates as the signed-in editor](cli-delegated-curation-signed-in.feature)
- [The CLI hands an editor the console link of the item it worked on](cli-console-links.feature)

## Publishing and operating a publication

Commands that create a publication, publish, render video and read how the site is running.

- [An operator runs a publication whose configuration lives in its backend](data-driven-operator-cli.feature)
- [The publish commands say honestly whether a page went live](cli-publish-guards.feature)
- [Render a narrated video from a Story and attach it](videos-commands.feature)
- [Procedures and knowledge queries without an AWS login](cli-automations-knowledge-signed-in.feature)
- [Read monitoring state without an AWS login](cli-monitors-overview.feature)
- [A reader build exports published content as a guest](guest-export.feature)

## Command groups that moved to the grammar

Old command names answer with their new name and run nothing.

- [Automation and distribution commands moved to the grammar](cli-automation-groups-renamed.feature)
- [References, knowledge and editorial operator commands on the grammar](cli-references-knowledge-editorial-operator-verbs.feature)
- [Ideas, editions, videos and readers on the grammar](cli-remaining-editorial-grammar.feature)
- [Images, figures, guidelines and system on the grammar](cli-visuals-system-grammar.feature)

## Not yet placed in the reading order

Added by scripts/generate_feature_chapters.py. Move each entry into the group it belongs to, and say in your own words what it specifies.

<!-- generated:chapter-features -->
- [A wrapped command runs unchanged on the caller's own sign-in](parity-adapter.feature)
- [A verb that moved onto the caller's token is one new file](parity-discovery.feature)
- [The session and system reads run on the caller's own sign-in from the command line and the hosted tools](parity-A15.feature)
- [The session and system reads run on the caller's own sign-in from the command line and the hosted tools](parity-A15.feature)
<!-- /generated:chapter-features -->
