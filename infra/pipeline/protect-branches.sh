#!/usr/bin/env bash
# Create (or bring back to the intended settings) the two repository rulesets that keep red changes off main and develop.
#
#   infra/pipeline/protect-branches.sh [--repo OWNER/REPO] [--dry-run]
#
# It asks no person for anything at merge time. The rules are all automatic, and the same on both branches:
#   - main and develop take changes only through a pull request (no required reviewers, zero approvals)
#   - the commit statuses `ts` and `python` must be success on the pull request's tip. The local gate posts them from our own hardware
#     (scripts/ci-worker, PPY-213725); the hosted tests.yml is dispatch-only and reports `ts (hosted)` and `python (hosted)`, which are not required
#   - no force-push, no deletion
# The bypass differs (Ryan, 2026-12-09):
#   - main: repository admins may bypass it (Ryan, 2026-12-12: "We can't wait" for the hosted queue). A release PR is merged with the admin
#     bypass only after the full suite passed locally (scripts/ci-local) on the release commit, until the local CI gate (PPY-a429d2) is on.
#     release.yml's back-merge of main into develop is a pull request from a back-merge/vX branch, queued by the worker like any
#     other, auto-merge on. That needs the repository settings "Allow GitHub Actions to create pull requests" and "Allow auto-merge".
#   - develop: repository admins may push directly, so board-only commits (project/, Kanbus) go straight to develop without a pull request.
#     GitHub cannot limit a bypass to paths, so the rule that code always goes through a pull request is a working rule, not an enforced one.
#     develop also does not hold pull requests whose commits no person authored (require_extra_approval_for_unattributed_changes false), so the
#     release workflow's back-merge pull requests merge on green tests; main keeps that hold.
# The release workflow requires the local gate's success for the commit's code tree before it publishes (release.yml, job `tests`), so a direct push to develop still publishes nothing red.
# Needs admin rights on the repository and the gh CLI (gh auth login). Safe to run again: it updates the rulesets of the same names, and turns
# the older single ruleset (main-and-develop-need-green-tests) into the main one.
set -u

REPO="AnthusAI/Papyrus"
MAIN_RULESET="main-needs-green-tests"
DEVELOP_RULESET="develop-needs-green-tests"
OLD_RULESET="main-and-develop-need-green-tests"
REPOSITORY_ADMIN_ROLE_ID=5
DRY_RUN=0

refuse() { printf 'REFUSED: %s\n' "$*" >&2; exit 2; }
fail() { printf 'FAILED: %s\n' "$*" >&2; exit 1; }

while [ $# -gt 0 ]; do
  case "$1" in
    --repo) REPO="${2:-}"; shift 2 ;;
    --dry-run) DRY_RUN=1; shift ;;
    -h|--help) sed -n '2,20p' "$0"; exit 0 ;;
    *) refuse "unknown argument $1 (see --help)" ;;
  esac
done
case "$REPO" in */*) ;; *) refuse "--repo must be OWNER/REPO" ;; esac
command -v gh >/dev/null 2>&1 || refuse "the gh CLI is needed (https://cli.github.com), then gh auth login"

ruleset_body() {  # name, branch ref, bypass actors (JSON array), require extra approval for unattributed changes (true|false)
  cat <<JSON
{
  "name": "$1",
  "target": "branch",
  "enforcement": "active",
  "conditions": {"ref_name": {"include": ["$2"], "exclude": []}},
  "bypass_actors": $3,
  "rules": [
    {"type": "deletion"},
    {"type": "non_fast_forward"},
    {"type": "pull_request", "parameters": {"required_approving_review_count": 0, "dismiss_stale_reviews_on_push": false, "require_code_owner_review": false, "require_last_push_approval": false, "required_review_thread_resolution": false, "require_extra_approval_for_unattributed_changes": $4}},
    {"type": "required_status_checks", "parameters": {"strict_required_status_checks_policy": false, "required_status_checks": [{"context": "ts"}, {"context": "python"}]}}
  ]
}
JSON
}

MAIN_BODY="$(ruleset_body "$MAIN_RULESET" refs/heads/main "[{\"actor_id\": $REPOSITORY_ADMIN_ROLE_ID, \"actor_type\": \"RepositoryRole\", \"bypass_mode\": \"always\"}]" true)"
DEVELOP_BODY="$(ruleset_body "$DEVELOP_RULESET" refs/heads/develop "[{\"actor_id\": $REPOSITORY_ADMIN_ROLE_ID, \"actor_type\": \"RepositoryRole\", \"bypass_mode\": \"always\"}]" false)"

if [ "$DRY_RUN" = 1 ]; then printf '[%s,\n%s]\n' "$MAIN_BODY" "$DEVELOP_BODY"; exit 0; fi

ruleset_id() { gh api "repos/$REPO/rulesets" --jq ".[] | select(.name == \"$1\") | .id" 2>/dev/null; }

apply() {  # name, body, fallback id to rename from
  local id; id="$(ruleset_id "$1")" || fail "could not list rulesets (admin rights on $REPO are needed)"
  [ -z "$id" ] && id="${3:-}"
  if [ -n "$id" ]; then
    echo "Updating ruleset $id as $1"
    printf '%s' "$2" | gh api --method PUT "repos/$REPO/rulesets/$id" --input - >/dev/null || fail "could not update $1"
  else
    echo "Creating ruleset $1"
    printf '%s' "$2" | gh api --method POST "repos/$REPO/rulesets" --input - >/dev/null || fail "could not create $1"
  fi
}

apply "$MAIN_RULESET" "$MAIN_BODY" "$(ruleset_id "$OLD_RULESET")"
apply "$DEVELOP_RULESET" "$DEVELOP_BODY"
gh api "repos/$REPO/rulesets" --jq '.[] | {id, name, enforcement}' || fail "could not read the rulesets back"
echo "Done. main and develop need a pull request with green ts and python checks; repository admins may bypass both (main only after a local full-suite pass)."
