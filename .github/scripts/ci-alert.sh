#!/usr/bin/env bash
# Called by .github/workflows/ci-alert.yml when a `check` run on main finishes (docs/ci.md).
# Red: open one issue, assigned to the owner, or add the run to the one already open.
# Green: if that issue is open, say so on it and close it. Cancelled or skipped: nothing.
# DRY_RUN=1 prints what it would do and changes nothing.
set -euo pipefail
: "${CONCLUSION:?}" "${RUN_URL:?}" "${HEAD_SHA:?}" "${EVENT:?}" "${OWNER:?}" "${REPO:?}"
TITLE="CI is red on main"
run() { if [ "${DRY_RUN:-}" = 1 ]; then printf 'would run:'; printf ' %q' "$@"; echo; else "$@"; fi; }

open=$(gh issue list -R "$REPO" --state open --limit 200 --json number,title \
  --jq "map(select(.title == \"$TITLE\")) | .[0].number // empty")
line="\`check\` on main: **$CONCLUSION** at ${HEAD_SHA:0:12} ($EVENT). Run: $RUN_URL"

case "$CONCLUSION" in
  failure|timed_out|startup_failure)
    if [ -n "$open" ]; then
      run gh issue comment "$open" -R "$REPO" --body "Still red. $line"
    else
      run gh issue create -R "$REPO" --title "$TITLE" --assignee "$OWNER" --label bug --body \
"$line

Opened by \`ci-alert\` (docs/ci.md). It stays open while main is red; each further red run adds a comment, and the first green run on main closes it."
    fi ;;
  success)
    if [ -n "$open" ]; then
      run gh issue comment "$open" -R "$REPO" --body "Green again. $line"
      run gh issue close "$open" -R "$REPO" --reason completed
    fi ;;
  *) echo "conclusion $CONCLUSION: nothing to do" ;;
esac
