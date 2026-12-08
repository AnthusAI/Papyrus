from __future__ import annotations


VERSION = "0.1.0"

TOP_LEVEL_HELP = """\
Usage: papyrus [--help] [--version] [--site SITE] [--auth iam] [--backend local|cloud] <group> <command> [options]

Agents: run `papyrus guide` (or `papyrus guide --list`) for task-first recipes with exact syntax. Every command has `--help`.

Operator groups:
  guide         Print the agent CLI guide (papyrus guide --list; papyrus guide TASK)

Signing in (which lane a command calls the site with):
  Signed in (the default): `papyrus login SITE` once, then every command runs as you. With no session a command refuses.
  --site SITE   Choose one of your signed-in sites for this command (or PAPYRUS_SITE).
  --auth iam    The operator lane: this process's own AWS credentials. Never chosen by itself; a worker, deploy or CI step that
                runs as its own AWS role declares it (or sets PAPYRUS_GRAPHQL_AUTH=iam).
  A CLI newer than the site's backend refuses what that backend cannot do; upgrade the site rather than switching lanes.

Backend selection:
  Use --backend local|cloud, PAPYRUS_BACKEND, or .papyrus/operator-cli.config.yaml.
  When unset, cloud is selected when GraphQL env is present; otherwise local pod path.
"""


def print_group_help(group: str) -> None:
  """`papyrus <group>`: every command of the group with a one-line description (from the usage table), the useful ones first."""
  from papyrus.operator.help_dispatch import group_text, route_tree

  node = route_tree().get(group)
  if node is None:
    print(TOP_LEVEL_HELP)
    return
  print(group_text([group], node))
