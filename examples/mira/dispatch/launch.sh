#!/bin/bash
# launchd entry for the Claude issue poller. The poller script's source of truth is dispatch/poller.sh on the
# repository's default branch. Each start fetches that branch into a dedicated clone and runs the copy it got,
# so changing the poller means merging a pull request. claude -p cannot write files under ~/.claude (the CLI's
# built-in sensitive-file protection), and this way it never has to: the script lives in POLLER_HOME, and only
# the state (POLLER_DIR, prompt.md included) stays under ~/.claude.
#
# Whatever is merged to the branch runs here at the next start, with the poller's rights. No merge, no change.
# touch $POLLER_HOME/hold keeps the copy in place (no fetch); rm it to follow the branch again.
# NO_EXEC=1 refreshes the copy and stops (an installer can seed run.sh with it).
H=${POLLER_HOME:-$HOME/claude-poller}
REPO=${POLLER_REPO:-$H/repo}
BRANCH=${POLLER_BRANCH:-main}
SRC=${POLLER_SRC:-dispatch/poller.sh}
LOG=${POLLER_DIR:-$HOME/.claude/claude-issue-poller}/run.log
# same guard as poller.sh: launchd starts no second copy while this one hangs, so no call may block forever
t() { perl -e 'alarm shift; exec @ARGV' "$@"; }
note() { echo "$(date) launch: $*" >> "$LOG"; }
have=$(cat "$H/run.sh.rev" 2>/dev/null)

if [ -e "$H/hold" ]; then
  :
elif ! t 60 git -C "$REPO" fetch -q origin "$BRANCH" </dev/null 2>>"$LOG"; then
  note "git fetch $BRANCH failed, keeping run.sh at ${have:0:7}"
else
  rev=$(git -C "$REPO" rev-parse "origin/$BRANCH")
  if [ "$rev" != "$have" ]; then
    # A dispatcher that is running keeps reading the file it opened: bash reads a script as it goes, so the
    # new copy must be a new file renamed over the old one, never the old file rewritten in place.
    tmp=$(mktemp "$H/run.sh.XXXXXX")
    if git -C "$REPO" show "$rev:$SRC" > "$tmp" 2>>"$LOG" && [ -s "$tmp" ] && bash -n "$tmp" 2>>"$LOG"; then
      chmod +x "$tmp"; mv -f "$tmp" "$H/run.sh"; echo "$rev" > "$H/run.sh.rev"
      note "run.sh ${have:0:7} -> ${rev:0:7} ($BRANCH)"
    else
      rm -f "$tmp"; note "run.sh at ${rev:0:7} is missing or does not parse, keeping ${have:0:7}"
    fi
  fi
fi

[ -s "$H/run.sh" ] || { note "no run.sh in $H"; exit 1; }
[ -z "$NO_EXEC" ] || exit 0
exec /bin/bash "$H/run.sh"
