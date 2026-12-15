#!/bin/bash
# Poll GitHub for issues waiting on Claude; only start Claude when there is work.
# Each pending issue gets its own claude -p run, up to max_par at once (MAX_PAR, or the file max-par).
# DRY=1 ./run.sh prints the pending list (with reasons) without the lock, Claude, or moving the stamp.
# skip: one "owner/repo#n" per line; those issues are being handled by an interactive session, leave them alone.
# GITHUB_OWNER (required): the user or organisation whose issues are dispatched.
# GH / CLAUDE / OSASCRIPT / POLLER_DIR swap in other binaries and a state dir (tests run it against fakes, with TICK and
# MIN_SCAN_GAP shortened). Credentials are whatever gh and claude already use (GH_TOKEN, the CLI's own login);
# this script reads no token files.
export PATH=/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin
D="${POLLER_DIR:-$HOME/.claude/claude-issue-poller}"
GH="${GH:-gh}"
CLAUDE="${CLAUDE:-claude}"
OSASCRIPT="${OSASCRIPT:-osascript}"
LOG="$D/run.log"
LOCK="$D/lock"
STAMP="$D/last-run"
SKIP="$D/skip"
FAIL="$D/fail.$$"
LOGS="$D/logs"
if [ -z "$GITHUB_OWNER" ]; then
  echo "GITHUB_OWNER is not set: name the GitHub user or organisation whose issues the poller dispatches" >&2
  [ -d "$D" ] && echo "$(date) GITHUB_OWNER is not set, nothing scanned" >> "$LOG"
  exit 2
fi
# Runs at once. A number in the file max-par overrides it and is read at every fill, so the limit can
# change while runs are going.
MAX_PAR=12
max_par() { local n; n=$(cat "$D/max-par" 2>/dev/null); case "$n" in ''|*[!0-9]*) echo $MAX_PAR;; *) echo "$n";; esac; }
# Runs per issue per wake-up. A rerun also needs a new Claude comment from the previous run (progress),
# so an issue Claude keeps leaving alone waits for the next wake-up instead of looping.
MAX_RUNS=3
# Runs per issue started in any 24 hours, across wake-ups. MAX_RUNS only bounds one wake-up and wake-ups come
# every 15 minutes: a thread left at queue/ready got a run every wake-up (20+ in a day), and an issue whose
# pending condition never cleared once got over a hundred in a day. 24 is one an hour on average. A number in
# the file max-runs-day overrides it and is read at every fill, like max-par; 0 means no cap.
# Start times are kept per issue in starts/<key>, one epoch a line. An issue at the cap is not started again
# until enough of its starts are 24 hours old. Each wake-up that finds it pending writes one run.log line, and
# every fill refreshes starts/<key>.capped, which poller_probe.py reports as run_cap on its incident issue.
# The stamp is kept only when the capped issue is waiting with a new-comment/mention: those are found by
# comparing with the stamp. Every other reason is found again from the labels and Claude's last comment,
# whatever the stamp says.
MAX_RUNS_DAY=24
max_runs_day() { local n; n=$(cat "$D/max-runs-day" 2>/dev/null); case "$n" in ''|*[!0-9]*) echo $MAX_RUNS_DAY;; *) echo "$n";; esac; }
STARTS="$D/starts"
# $1: issue key. Its starts inside the window, oldest first.
day_starts() { awk -v min=$(( $(date +%s) - 86400 )) '$1 ~ /^[0-9]+$/ && $1 > min' "$STARTS/$1" 2>/dev/null; }
# While runs are going, re-scan whenever one finishes, and at least this often when a slot is free.
POLL_EVERY=900
MIN_SCAN_GAP=${MIN_SCAN_GAP:-60}
# seconds between checks on the runs (tests shorten it)
TICK=${TICK:-15}
# launchd never starts a second copy while this one is alive, so nothing here may block forever:
# once a single gh call hung on a network blip and the poller sat dead for most of a day.
t() { perl -e 'alarm shift; exec @ARGV' "$@"; }
GH_TIMEOUT=90
CLAUDE_TIMEOUT=14400
# A pid counts only while it is still this script (pids get reused after a reboot).
alive() { kill -0 "$1" 2>/dev/null && ps -o command= -p "$1" 2>/dev/null | grep -q 'run\.sh'; }
# Another dispatcher that is still going: each one leaves its pid in work.*/dispatcher.
peers_alive() {
  local f
  for f in "$D"/work.*/dispatcher; do
    [ -e "$f" ] && [ "$f" != "$W/dispatcher" ] && alive "$(cat "$f")" && return 0
  done
  return 1
}
# TAKEOVER=1 starts next to a dispatcher that is busy, to bring in a new script without killing its runs
# (launchd kills a job's whole process group, runs included, when the dispatcher dies). The new one marks
# everything pending as .stop in the old one's work dir, counts the old one's runs against the limit and
# never starts an issue the old one is running; the old one finishes what it has and exits. Start it as a
# one-off launchd job (takeover.plist), not from a shell that may go away.
if [ -z "$DRY" ]; then
  OWNLOCK=
  if [ -z "$TAKEOVER" ]; then
    if ! mkdir "$LOCK" 2>/dev/null; then
      # stale lock: the dispatcher that took it is gone (a wake-up with reruns can outlast any fixed age)
      if alive "$(cat "$LOCK/pid" 2>/dev/null)"; then exit 0; fi
      rm -rf "$LOCK"; mkdir "$LOCK" || exit 0
    fi
    echo $$ > "$LOCK/pid"
    if peers_alive; then rm -rf "$LOCK"; exit 0; fi
    OWNLOCK=$LOCK
    # work dirs left by dispatchers that died without their trap
    for w in "$D"/work.*; do
      [ -e "$w/dispatcher" ] && ! alive "$(cat "$w/dispatcher")" && rm -rf "$w"
    done
  fi
  W=$(mktemp -d "$D/work.XXXXXX") || { rm -rf ${OWNLOCK:+"$OWNLOCK"}; exit 1; }
  echo $$ > "$W/dispatcher"
  trap 'rm -rf ${OWNLOCK:+"$OWNLOCK"} "$W"; rm -f "$FAIL"' EXIT
else
  trap 'rm -f "$FAIL"' EXIT
fi
[ -f "$STAMP" ] || date -u +%Y-%m-%dT%H:%M:%SZ > "$STAMP"
[ -f "$SKIP" ] || : > "$SKIP"
SINCE=$(cat "$STAMP")
# The next stamp is 10 minutes back: search's index lags, so a comment posted just before this scan can still
# show the old updatedAt and hit the cache. If the stamp moved past it, the next scan would skip it for good.
# Comments of the last 10 minutes are checked again; those Claude already answered are not picked up twice,
# since anything older than Claude's last comment never counts.
NOW=$(date -u -v-10M +%Y-%m-%dT%H:%M:%SZ)
RECENT=$(date -u -v-3d +%Y-%m-%dT%H:%M:%SZ)
RECENT_DAY=$(date -u -v-3d +%Y-%m-%dT00:00:00Z)

# A comment is Claude's if its first line is the hidden "<!-- claude -->" marker (anchored: an orchestrator
# comment quoting a Claude comment, marker and all, is still a new instruction). The orchestrator addresses
# Claude with "[Claude] ..." too, which is why Claude's own comments need the marker.
# Orchestrator notes that dispatch nothing start with "Orchestrator note (no dispatch)" and do not count as new
# comments (the orchestrator keeps work out of such notes).
# The poller's own run receipts ("<!-- claude-receipt -->", see receipt() below) count as nobody's comment.
# Prints "repo#n<TAB>reason<TAB>Claude's last comment time<TAB>created" for each issue waiting on Claude:
#   queue/ready                agent/claude issue marked ready
#   new-unclaimed              agent/claude issue with no queue/ label that Claude never commented on
#   claimed-undelivered        within 3 days, Claude's last comment is "[Claude] Claimed...", "Unfinished..." or
#                              "Continuing..." (that run died or ran out)
#   new-comment / mention      non-Claude comment newer than the stamp and Claude's last reply; on issues without
#                              agent/claude it must name Claude ("assign ... Claude", "@claude"), or be a new body
#                              that mentions Claude and whose title is not tagged for another agent
#                              (bodies tagged "[codex]" saying "assign this to codex, do not wait for Claude" used
#                              to get a no-op run every wake-up, so the title tag gates every body match)
# Issues tagged agent/gpt or agent/orchestrator are not Claude's, unless they also carry agent/claude (joint
# threads: a dispatch to Claude on a thread with all three tags must not sit unseen).
# agent/auto and agent/gemini are other routes outside the dispatch protocol: same rule, never picked up
# without agent/claude.
# Wait registry (park/signal semantics). A Claude comment may carry one or more hidden markers
#   <!-- wait v=1 {"key":"human-decision","kind":"human_decision","gen":3,"not_before":null,"until":null,"on_timeout":"remind","checkpoint":"..."} -->
# Only the markers in Claude's last comment are live: any later Claude comment settles them. A marker whose gen
# is below the highest gen Claude ever registered for that key is stale and ignored (cancel invariant), and so is
# a non-Claude comment carrying <!-- signal key=K gen=N --> with N below that gen. queue/completed cancels all.
# While a wait is live:
#   not_before in the future   parked: nothing is dispatched except a new new-comment/mention (a human never
#                              gets silenced)
#   otherwise                  queue/ready and claimed-undelivered no longer dispatch (they were the no-op
#                              re-runs: once over a hundred in a day); a new-comment/mention does, as the signal,
#                              with key and gen in the reason; kind not_before dispatches once as due; past until
#                              with on_timeout blocked/expire dispatches once as wait-timeout (remind is not
#                              dispatched; reminders are posted out of band)
#   v other than 1             not dispatched at all, whatever else is pending (an unknown format is never guessed)
# No marker: nothing changes. Lines starting "#wait" are pending()'s run.log notes (parked, waiting, overdue).
JQ_PENDING='
  [.labels[].name] as $l
  | select(($l|index("agent/claude"))
           or ([$l[]|select(. == "agent/gpt" or . == "agent/orchestrator" or . == "agent/auto" or . == "agent/gemini")]|length == 0))
  | def mine: (.b|test("^\\s*<!-- ?claude ?-->"; "i"));
    ([{t:.createdAt, b:(.body // ""), body:true}] + [.comments[]|{t:.createdAt, b:.body, body:false}]
     | map(select(.b|test("^\\s*<!-- ?claude-receipt")|not))) as $cs
  | [$cs[]|select(.body|not)|select(mine)] as $claude
  | ($claude|last|.t // "") as $lc
  | def waits: [scan("<!-- ?wait v=([0-9]+) (\\{[^\\n]*?\\}) ?-->")
                | {v: (.[0]|tonumber), w: (.[1] | try fromjson catch null)}
                | .ok = ((.w|type) == "object" and (.w.key|type) == "string" and ((.w.gen // 0)|type) == "number"
                         and all(.w.not_before, .w.until; . == null or (type == "string" and test("^\\d{4}-\\d\\d-\\d\\dT\\d\\d:\\d\\d:\\d\\dZ$"))))];
    ([$claude[]|.b|waits[]|select(.ok)] | group_by(.w.key) | map({key: .[0].w.key, value: (map(.w.gen // 0)|max)})
     | from_entries) as $gens
  | def stale: [scan("<!-- ?signal key=([^ >]+) gen=([0-9]+)")] | any(($gens[.[0]] // -1) > (.[1]|tonumber));
    [$cs[]|select(.t > $since and .t > $lc and (mine|not)
                 and (.b|test("^\\s*Orchestrator note \\(no dispatch\\)")|not) and (.b|stale|not))] as $new
  | .title as $title
  | .createdAt as $created
  | ($l|index("agent/claude")) as $labeled
  | (if $l|index("queue/completed") then [] else ($claude|last|.b // ""|waits) end) as $lw
  | [$lw[]|select(.ok and .v == 1 and (.w.gen // 0) >= $gens[.w.key])|.w] as $live
  | [ (if $labeled and ($l|index("queue/ready")) then "queue/ready" else empty end),
      (if $labeled and ($l|map(startswith("queue/"))|any|not) and ($claude|length == 0) then "new-unclaimed" else empty end),
      (if $lc > $recent and (($claude|last|.b)|test("^\\s*(<!-- ?claude[^>]*-->\\s*)?\\[Claude\\]\\s*(Claimed|Unfinished|Continuing)")) then "claimed-undelivered (\($lc))" else empty end),
      (if $labeled then (if ($new|length > 0) then "new-comment" else empty end)
       elif any($new[];
         if .body then (.b|test("claude"; "i"))
           and ($title|test("^\\s*\\[(codex|gpt|orchestrator|deepseek|gemini|auto)\\]"; "i")|not)
         else (.b|test("assign[^\\n]*Claude|@claude"; "i")) end)
       then "mention" else empty end) ]
  | map(select(. == "new-comment" or . == "mention")) as $human
  | def tag: "key=\(.key) gen=\(.gen // 0)";
    [$live[]|select(.not_before != null and .not_before > $now)] as $parked
  | [$live[]|select(.until != null and .until <= $now and (.not_before == null or .not_before <= $now))] as $overdue
  | if any($lw[]; .ok|not) then "#wait\t\($ref)\tunreadable wait marker in Claude'"'"'s last comment, ignored" else empty end,
    (if any($lw[]; .ok and .v != 1) then
      "#wait\t\($ref)\twait marker v=\([$lw[]|select(.ok and .v != 1)|.v]|max) not understood, not dispatched"
    elif ($live|length) == 0 then (select(length > 0) | .)
    elif ($parked|length) > 0 then
      if ($human|length) > 0 then $human + ["parked-woken-by-comment \($parked|map(tag)|join(" "))"]
      else "#wait\t\($ref)\tparked \($parked|map(tag)|join(" ")) until \($parked|map(.not_before)|max)" end
    else
      ( (if ($human|length) > 0 then $human + ["wake \($live|map(tag)|join(" "))"] else [] end)
        + [$live[]|select(.kind == "not_before" and .not_before != null)|"due \(tag)"]
        + (if ($human|length) > 0 then []
           else [$overdue[]|select(.on_timeout == "blocked" or .on_timeout == "expire")|"wait-timeout \(tag) (on_timeout=\(.on_timeout))"] end)
      ) as $rs
      | if ($rs|length) > 0 then $rs
        elif ($overdue|length) > 0 then "#wait\t\($ref)\toverdue \($overdue|map(tag)|join(" ")), on_timeout=remind is not dispatched"
        else "#wait\t\($ref)\twaiting \($live|map(tag + " kind=\(.kind // "?")")|join(" "))" end
    end)
  | if type == "string" then .
    else "\($ref)\t\(join(", "))\t\(if $lc == "" then "-" else $lc end)\t\($created)" end'

# Any failed or timed-out gh call leaves $FAIL behind, and then the stamp does not move,
# so comments posted in the meantime are seen again on the next wake-up instead of being skipped.
# A list that fills SEARCH_LIMIT may have dropped issues, and an issue whose JSON jq cannot read was not
# really scanned: both count as errors too (both lists once sat just under an old limit of 100).
SEARCH_LIMIT=1000
# Each time the GraphQL budget ran out, every run that finished used to set off another full scan, hundreds
# of failing calls a time for 10-20 minutes. Now the first rate-limit error ends the scan, and no scan and no
# new run starts until the bucket resets. The reset time comes from GET /rate_limit, which costs nothing.
# The secondary limit gives no reset time: wait 60s, doubling up to an hour.
BACKOFF="$D/backoff-until"
backing_off() { local u; u=$(cat "$BACKOFF" 2>/dev/null); case "$u" in ''|*[!0-9]*) return 1;; esac; [ "$(date +%s)" -lt "$u" ]; }
# $1: stderr of a failed gh call. Starts a backoff and returns 0 if it was a rate limit.
rate_limited() {
  local now until secs
  grep -q -i -E 'rate limit|HTTP 429' "$1" 2>/dev/null || return 1
  now=$(date +%s)
  if grep -q -i 'secondary rate limit' "$1"; then
    secs=$(cat "$BACKOFF.secs" 2>/dev/null); case "$secs" in ''|*[!0-9]*) secs=30;; esac
    secs=$((secs * 2)); [ $secs -le 3600 ] || secs=3600
    echo $secs > "$BACKOFF.secs"; until=$((now + secs))
  else
    until=$(t $GH_TIMEOUT "$GH" api rate_limit --jq '[.resources[]|select(.remaining == 0)|.reset]|max // empty' </dev/null 2>/dev/null)
    case "$until" in ''|*[!0-9]*) until=$((now + 300));; esac
    [ "$until" -gt "$now" ] || until=$((now + 60))
  fi
  # several calls can hit the limit at once; keep the latest end
  [ "$until" -gt "$(cat "$BACKOFF" 2>/dev/null || echo 0)" ] 2>/dev/null || return 0
  echo "$until" > "$BACKOFF"
  echo "$(date) GitHub rate limit, no scans or new runs until $(date -r "$until")" >> "$LOG"
}
# Discovery used to be two `gh search issues` per scan. Search sends no ETag (Cache-Control: no-cache), so
# every scan cost 2 of the 30/minute search bucket even when nothing had changed, and the runs' own searches
# share that bucket. Now it is the REST list GET /issues (filter=all: every repo the credentials can see,
# narrowed to GITHUB_OWNER, pull requests dropped), with If-None-Match. An unchanged page comes back
# 304 Not Modified, which GitHub does not count against the core limit (x-ratelimit-used did not move over
# three 304s), and the copy from the last 200 is used. REST lists also read the database, not the search
# index, so they do not lag the way search does.
# Prints "repo#n<TAB>updatedAt". $1: path with query, without per_page/page.
LIST_PAGES=$((SEARCH_LIMIT / 100))
rest_list() {
  local path=$1 page=1 f out err st etag hdr n
  while :; do
    f="$CACHE/list-$(printf '%s' "$path" | shasum | cut -c1-12).$page"
    out=$(mktemp "$D/out.XXXXXX") || { touch "$FAIL"; return; }
    err="$out.err"
    # send the ETag only together with the copy it belongs to (the weekly cache sweep may have taken one)
    hdr=()
    [ -s "$f.json" ] && [ -s "$f.etag" ] && hdr=(-H "If-None-Match: $(cat "$f.etag")")
    t $GH_TIMEOUT "$GH" api -i "${hdr[@]}" "$path&per_page=100&page=$page" </dev/null >"$out" 2>"$err"
    # gh exits 1 on a 304; the status line tells
    st=$(head -1 "$out" | awk '{print $2}')
    if [ "$st" = 304 ] && [ ${#hdr[@]} -gt 0 ]; then
      echo 304 >> "$CACHE/lists.$$"
    elif [ "$st" = 200 ] \
        && awk 'b { print; next } /^\r?$/ { b = 1 }' "$out" > "$f.json.$$" \
        && jq -e 'type == "array"' "$f.json.$$" >/dev/null 2>&1; then
      etag=$(awk '/^\r?$/ { exit } tolower($0) ~ /^etag:/ { sub(/^[^:]*: */, ""); sub(/\r$/, ""); print }' "$out")
      mv "$f.json.$$" "$f.json"
      if [ -n "$etag" ]; then echo "$etag" > "$f.etag"; else rm -f "$f.etag"; fi
      echo 200 >> "$CACHE/lists.$$"
    else
      rm -f "$f.json.$$"
      cat "$err" >> "$LOG"; touch "$FAIL"; rate_limited "$err"
      echo "$(date) gh api $path page $page failed (${st:-no status})" >> "$LOG"
      rm -f "$out" "$err"; return
    fi
    rm -f "$out" "$err"
    jq -r --arg owner "$GITHUB_OWNER" '.[] | select(.pull_request == null and .repository.owner.login == $owner)
           | .repository.full_name + "#" + (.number|tostring) + "\t" + .updated_at' "$f.json"
    n=$(jq length "$f.json")
    [ "$n" -ge 100 ] || return
    page=$((page + 1))
    if [ $page -gt $LIST_PAGES ]; then
      touch "$FAIL"; echo "$(date) gh api $path hit the $SEARCH_LIMIT limit, results may be cut" >> "$LOG"; return
    fi
  done
}
# One scan used to cost one GraphQL call per open issue (close to 300), and a scan runs every time a run
# finishes: the 5000/hour budget once ran out three times in one afternoon, the poller went blind and the
# runs' own gh calls failed with it. So an issue is fetched again only when the list shows a new
# updatedAt (comments, labels and edits all move it) or its copy is older than CACHE_MAX_MIN.
# The copy is keyed on the updatedAt that issue view itself returned, not the list's: if view read a replica
# without the newest comment, its updatedAt is older than the list's, and the next scan fetches again.
CACHE="$D/cache"
CACHE_MAX_MIN=360
view() {
  local ref=$1 upd=$2 f tmp
  f="$CACHE/$(tr '/#' '__' <<<"$ref").json"
  if [ -s "$f" ] && [ "$(cat "$f.upd" 2>/dev/null)" = "$upd" ] && [ -z "$(find "$f" -mmin +$CACHE_MAX_MIN)" ]; then
    cat "$f"; return
  fi
  tmp="$f.$$"
  if t $GH_TIMEOUT "$GH" issue view "${ref#*#}" -R "${ref%#*}" --json title,labels,createdAt,updatedAt,body,comments </dev/null > "$tmp" 2>"$tmp.err" \
      && [ -s "$tmp" ]; then
    mv "$tmp" "$f"; jq -r '.updatedAt // empty' "$f" > "$f.upd" 2>/dev/null; echo x >> "$CACHE/fetched.$$"; cat "$f"
  else
    cat "$tmp.err" >> "$LOG"; rate_limited "$tmp.err"
    rm -f "$tmp"; touch "$FAIL"; echo "$(date) gh issue view $ref failed" >> "$LOG"
  fi
  rm -f "$tmp.err"
}
pending() {
  local list ref upd now line
  if backing_off; then
    touch "$FAIL"; echo "$(date) rate-limit backoff until $(date -r "$(cat "$BACKOFF")"), scan skipped" >> "$LOG"; return
  fi
  mkdir -p "$CACHE" && find "$CACHE" -type f -mtime +7 -delete
  : > "$CACHE/fetched.$$"; : > "$CACHE/lists.$$"
  # both lists can return the same issue; keep its newest updatedAt. The second list starts at midnight UTC
  # three days back, a little wider than RECENT, so its URL (and ETag) holds for a whole day.
  list=$({ rest_list 'issues?filter=all&state=open&labels=agent/claude'
           backing_off || rest_list "issues?filter=all&state=open&sort=updated&direction=desc&since=$RECENT_DAY"
         } | sort -t "$(printf '\t')" -k1,1 -k2,2r | awk -F'\t' -v skip="$SKIP" '
               BEGIN { while ((getline l < skip) > 0) s[l] }
               !($1 in s) && !seen[$1]++')
  # a list cut short by a rate limit leaves the list short; the next scan after the backoff sees everything
  backing_off && list=
  now=$(date -u +%Y-%m-%dT%H:%M:%SZ)
  while IFS="$(printf '\t')" read -r ref upd; do
    [ -n "$ref" ] || continue
    backing_off && break
    view "$ref" "$upd" \
      | jq -r --arg since "$SINCE" --arg recent "$RECENT" --arg now "$now" --arg ref "$ref" "$JQ_PENDING" 2>>"$LOG" \
      || { touch "$FAIL"; echo "$(date) jq could not read $ref" >> "$LOG"; }
  done <<<"$list" | while IFS= read -r line; do
    case "$line" in '#wait'*) echo "$(date) ${line#'#wait'?}" | tr '\t' ' ' >> "$LOG";; *) printf '%s\n' "$line";; esac
  done
  if [ -n "$DRY" ]; then ref=/dev/stderr; else ref=$LOG; fi
  echo "$(date) scan: $(grep -c . <<<"$list") issues, $(grep -c x "$CACHE/fetched.$$") fetched," \
    "lists $(grep -c 200 "$CACHE/lists.$$") changed $(grep -c 304 "$CACHE/lists.$$") not modified" >> "$ref"
  backing_off || rm -f "$BACKOFF.secs"
  rm -f "$CACHE/fetched.$$" "$CACHE/lists.$$"
}
# Slot order when there are more issues than slots: claimed-undelivered, then fresh asks (new-unclaimed,
# mention, new-comment), then queue/ready; oldest first.
order() {
  awk -F'\t' '{ r = ($2 ~ /claimed-undelivered/) ? 0 : (($2 ~ /new-unclaimed|mention|new-comment/) ? 1 : 2); print r "\t" $0 }' \
    | sort -t "$(printf '\t')" -k1,1n -k5,5 | cut -f2-
}
# KEEP: a Claude run failed or timed out, an issue still had work after MAX_RUNS, or an issue at
# MAX_RUNS_DAY is waiting with a new-comment/mention;
# keep the stamp so the leftover new-comment/mention items are still detected on the next wake-up.
stamp() {
  if [ -e "$FAIL" ]; then echo "$(date) gh errors, stamp kept at $SINCE" >> "$LOG"
  elif [ -n "$KEEP" ]; then echo "$(date) unfinished ($KEEP), stamp kept at $SINCE" >> "$LOG"
  else echo "$NOW" > "$STAMP"; fi
}

# Per-issue state in $W, keyed owner_repo_n: .pid while running, .rc when it ends,
# .runs (count), .lc (Claude's last comment when it started), .stop (no more runs this wake-up),
# .capped (the run-cap line for this wake-up is in run.log).
key() { tr '/#' '__' <<<"$1"; }
running() { ls "$W"/*.pid 2>/dev/null | wc -l | tr -d ' '; }
# Runs of a dispatcher this one is taking over from: live pids in the other work dirs.
peer_runs() {
  local f n=0
  for f in "$D"/work.*/${1:-*}.pid; do
    [ -e "$f" ] || continue
    case "$f" in "$W"/*) continue;; esac
    alive "$(cat "$f")" && n=$((n+1))
  done
  echo $n
}
total() { echo $(( $(running) + $(peer_runs) )); }
# Execution config (dispatch protocol). Before this, no run got --model, so every issue ran on the CLI default
# whatever its exec-config said. Same reading as the orchestrator's own exec-config parser: body plus
# non-Claude comments, the last exec-config block wins (a cheap-task block counts only when it sets model or
# effort), keys case-insensitive, values may be quoted.
# A missing or bad block never blocks a run: each unusable item falls back to opus/medium and the reason is
# printed, so the run and the receipt can say so in the thread. Reads the copy the scan cached.
# Prints "<model id><TAB><effort><TAB><config|default><TAB><notes>".
JQ_EXEC='
  def unq: gsub("^\\s+|\\s+$"; "") | gsub("^[`\"\u0027]+|[`\"\u0027]+$"; "") | ascii_downcase;
  {"fable": "claude-fable-5-2", "opus": "claude-opus-5-5"} as $ids
  | {"deepseek-flash": "deepseek", "deepseek-v4-pro": "deepseek"} as $others
  | ([.body // ""] + [.comments[]?.body // "" | select(test("^\\s*<!-- ?claude"; "i")|not)])
  | join("\n") | gsub("\r"; "") | split("\n")
  | reduce .[] as $line ({on: null, f: {}, odd: [], last: null};
      if .on == null then
        if ($line|test("^\\s*```(exec-config|cheap-task)[ \\t]*$"))
        then .on = ($line|capture("```(?<k>[a-z-]+)").k) | .f = {} | .odd = [] else . end
      elif ($line|test("^\\s*```")) then
        (if .on == "exec-config" or (.f|has("model") or has("effort")) then .last = {f, odd} else . end) | .on = null
      elif ($line|test(":")) then
        ($line|sub(":.*"; "")|gsub("\\s"; "")|ascii_downcase) as $k
        | .f[$k] = ($line|sub("^[^:]*:"; "")|unq)
        | if .on == "exec-config" and ($k != "model" and $k != "effort") then .odd += [$line] else . end
      elif ($line|test("^\\s*$")) or .on != "exec-config" then .
      else .odd += [$line] end)
  | (if .on == "exec-config" then ["exec-config block has no closing ```, block ignored"] else [] end) as $open
  | if .last == null then
      ["claude-opus-5-5", "medium", "default", ($open + ["no exec-config block in the thread, using default opus/medium"] | join("; "))]
    else
      .last.f.model as $m | .last.f.effort as $e
      | [ (if $m == null or $m == "" then "claude-opus-5-5" else ($ids[$m] // "claude-opus-5-5") end),
          (if $e == "low" or $e == "medium" or $e == "high" then $e else "medium" end),
          "config",
          ($open
           + (if $m == null or $m == "" then ["no model given, using opus"]
              elif $ids[$m] then [] elif $others[$m] then ["model `\($m)` belongs to \($others[$m]), using opus"]
              else ["model `\($m)` not in fable|opus, using opus"] end)
           + (if $e == null or $e == "" then ["no effort given, using medium"]
              elif ($e == "low" or $e == "medium" or $e == "high") then []
              else ["effort `\($e)` not in low|medium|high, using medium"] end)
           + (.last.odd | map("ignored unreadable line `\(.)`"))
           | join("; ")) ]
    end
  | join("\t")'
exec_cfg() {
  jq -r "$JQ_EXEC" "$CACHE/$(key "$1").json" 2>>"$LOG" \
    || printf 'claude-opus-5-5\tmedium\tdefault\tno scan cache for this issue, using default opus/medium\n'
}
# Where the CLI writes the transcript of a run started in the current directory (-private-tmp for /private/tmp).
projects() { echo "${CLAUDE_PROJECTS:-$HOME/.claude/projects/$(pwd -P | sed 's/[^A-Za-z0-9]/-/g')}"; }
start() {
  local ref=$1 reason=$2 k out model effort src notes sid how=default
  k=$(key "$ref")
  out="$LOGS/$k-$(date +%Y%m%d-%H%M%S).log"
  echo $(( $(cat "$W/$k.runs" 2>/dev/null || echo 0) + 1 )) > "$W/$k.runs"
  echo "$ref" > "$W/$k.ref"
  echo "$out" > "$W/$k.out"
  date -u +%Y-%m-%dT%H:%M:%SZ > "$W/$k.t0"
  IFS="$(printf '\t')" read -r model effort src notes <<<"$(exec_cfg "$ref")"
  [ "$src" = config ] && how="from exec-config"
  sid=$(uuidgen | tr 'A-Z' 'a-z')
  printf '%s\t%s\t%s\t%s\t%s\n' "$sid" "$model" "$effort" "$src" "$notes" > "$W/$k.exec"
  echo "$(date) starting claude ($(cat "$W/$k.runs")): $ref ($reason) $model/$effort ($src) session $sid log ${out#$D/}" >> "$LOG"
  ( t $CLAUDE_TIMEOUT "$CLAUDE" -p "$(cat "$D/prompt.md")

Issue assigned to you for this run (issue<TAB>reason):
$ref	$reason
Execution config for this run: model $model, effort $effort (source: $src${notes:+; $notes})
Add the line \"Execution: model $model, effort $effort ($how${notes:+; $notes})\" to your claim comment, exactly as written here; do not copy the values from the issue.${notes:+ Some exec-config items in the thread did not apply (see above); say so in the claim comment.}
If this run leaves a comment in the thread, the poller posts an execution receipt afterwards (<!-- claude-receipt -->) with the model/effort the CLI actually used; do not write one yourself. A run that posts nothing gets no receipt." \
      --model "$model" --effort "$effort" --session-id "$sid" \
      --settings "{\"cleanupPeriodDays\": $(transcript_days)}" \
      --permission-mode acceptEdits \
      --allowedTools "Read" "Edit" "Write" "Bash(gh:*)" "Bash(git:*)" "Bash(python3:*)" "Bash(ls:*)" "Bash(cat:*)" "Bash(grep:*)" "Bash(mkdir:*)" "Bash(shasum:*)" "Bash(curl:*)" "WebFetch" "Bash(file:*)" "Bash(sips:*)" "Bash(find:*)" "Bash(wc:*)" "Bash(head:*)" \
      </dev/null > "$out" 2>&1
    echo $? > "$W/$k.rc.tmp" && mv "$W/$k.rc.tmp" "$W/$k.rc" ) &
  echo $! > "$W/$k.pid"
  # the count behind MAX_RUNS_DAY; starts that have left the window are dropped here
  { day_starts "$k"; date +%s; } > "$STARTS/$k.$$" && mv "$STARTS/$k.$$" "$STARTS/$k"
  rm -f "$STARTS/$k.capped"
}
# After each run, post what the CLI actually ran (model and effort of every assistant message in the run's
# transcript, as the API reported them), not what the issue asked for, so the orchestrator can check the
# routing. Marker "<!-- claude-receipt -->": JQ_PENDING ignores it, so a receipt is neither a new instruction
# nor Claude's progress. touch $D/no-receipt turns receipts off (the run.log line stays).
# A run that left no Claude comment in the thread did nothing there, so it gets no receipt. A long thread kept
# at queue/ready between weekly rounds is dispatched every wake-up, each run rightly posts nothing, and each
# used to get a receipt anyway: 20+ in a day. One REST call (core bucket) asks for "<!-- claude -->" comments
# since the run started; if that call fails the receipt is posted as before.
posted() {
  local ref=$1 t0=$2 n
  [ -n "$t0" ] || return 0
  n=$(t $GH_TIMEOUT "$GH" api "repos/${ref%#*}/issues/${ref#*#}/comments?since=$t0&per_page=100" \
        --jq '[.[] | select(.body | test("^\\s*<!-- ?claude ?-->"; "i"))] | length' </dev/null 2>>"$LOG") || return 0
  case "$n" in ''|*[!0-9]*) return 0;; esac
  [ "$n" -gt 0 ]
}
receipt() {
  local k=$1 rc=$2 ref sid model effort src notes f got body
  ref=$(cat "$W/$k.ref")
  IFS="$(printf '\t')" read -r sid model effort src notes < "$W/$k.exec" || return 0
  f="$(projects)/$sid.jsonl"
  got=$(jq -rs '[.[] | select(.type == "assistant" and (.message.model // "<synthetic>") != "<synthetic>")]
                | unique_by(.message.id) | group_by([.message.model, (.effort // "?")])
                | map("\(.[0].message.model)/\(.[0].effort // "?") x\(length)") | join(", ")' "$f" 2>/dev/null)
  echo "$(date) receipt $ref: actual ${got:-unknown} asked $model/$effort ($src) session $sid" >> "$LOG"
  [ -e "$D/no-receipt" ] && return 0
  if ! posted "$ref" "$(cat "$W/$k.t0" 2>/dev/null)"; then
    echo "$(date) receipt $ref: no Claude comment since the run started, not posted" >> "$LOG"; return 0
  fi
  body="<!-- claude-receipt -->
[Claude poller] Execution receipt: actual ${got:-unverified (no assistant messages in the transcript of this run)}; poller passed \`--model $model --effort $effort\` (source $src)${notes:+; $notes}. Run $(cat "$W/$k.runs"), exit $rc, session \`$sid\`."
  printf '%s\n' "$body" > "$W/$k.receipt"
  t $GH_TIMEOUT "$GH" issue comment "${ref#*#}" -R "${ref%#*}" --body-file "$W/$k.receipt" </dev/null >/dev/null 2>"$W/$k.receipt.err" \
    || { cat "$W/$k.receipt.err" >> "$LOG"; rate_limited "$W/$k.receipt.err"; echo "$(date) receipt comment on $ref failed" >> "$LOG"; }
  rm -f "$W/$k.receipt" "$W/$k.receipt.err"
}
# Session transcripts are kept 90 days. A number in $D/transcript-days overrides it. Once a day this removes
# every <project>/<uuid>.jsonl under the CLI's projects dir whose last write is older than that, together with
# its <uuid>/ dir (subagents, tool-results), and <uuid>/ dirs left without a transcript once nothing in them is
# newer. memory/, sessions-index.json and anything else not named by a session UUID stay. The CLI's own
# cleanupPeriodDays is not relied on: left unset (default 30), transcripts far older than that were still on
# disk, so it is not what removes them. Each run also gets --settings cleanupPeriodDays so the CLI, should it
# prune, uses the same number.
TRANSCRIPT_DAYS=90
transcript_days() { local n; n=$(cat "$D/transcript-days" 2>/dev/null); case "$n" in ''|0|*[!0-9]*) echo $TRANSCRIPT_DAYS;; *) echo "$n";; esac; }
prune_transcripts() {
  local root=${CLAUDE_PROJECTS_ROOT:-$HOME/.claude/projects} days mins f s n=0 m=0 uuid='[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}'
  [ -d "$root" ] || return 0
  [ -z "$(find "$D/transcripts-pruned" -mmin -1440 2>/dev/null)" ] || return 0
  touch "$D/transcripts-pruned"
  days=$(transcript_days); mins=$((days * 1440))
  while IFS= read -r f; do
    s=${f%.jsonl}
    rm -f "$f" && rm -rf "$s" && n=$((n + 1))
  done < <(find "$root" -mindepth 2 -maxdepth 2 -type f -name '*.jsonl' -mmin +$mins | grep -E "/$uuid\.jsonl$")
  while IFS= read -r s; do
    [ ! -e "$s.jsonl" ] && [ -z "$(find "$s" -type f -mmin -$mins -print -quit)" ] && rm -rf "$s" && m=$((m + 1))
  done < <(find "$root" -mindepth 2 -maxdepth 2 -type d | grep -E "/$uuid$")
  echo "$(date) transcripts: kept ${days}d under $root, removed $n sessions and $m orphan dirs" >> "$LOG"
}
reap() {
  local f k rc
  for f in "$W"/*.rc; do
    [ -e "$f" ] || continue
    k=$(basename "$f" .rc); rc=$(cat "$f")
    rm -f "$f" "$W/$k.pid"
    echo "$(date) claude exit=$rc: $(cat "$W/$k.ref")" >> "$LOG"
    receipt "$k" "$rc"
    if [ "$rc" -ne 0 ]; then KEEP="claude exit $rc"; touch "$W/$k.stop"; fi
    if [ "$rc" -ne 0 ] && grep -q "Failed to authenticate" "$(cat "$W/$k.out")" 2>/dev/null; then NOAUTH=1; fi
    FREED=1
  done
}
# Once the CLI's OAuth login expired and could not refresh: for a day and a half every run died in 15s with
# "Failed to authenticate", and only run.log knew. Check before starting runs, and tell the operator on screen.
logged_in() { t 30 "$CLAUDE" auth status </dev/null 2>/dev/null | grep -q '"loggedIn": *true'; }
auth_alert() {
  echo "$(date) claude CLI not logged in; an operator must run: claude auth login" >> "$LOG"
  KEEP="claude not logged in"
  # at most one notification every 2 hours
  if [ -z "$(find "$D/auth-alert" -mmin -120 2>/dev/null)" ]; then
    touch "$D/auth-alert"
    t 10 "$OSASCRIPT" -e 'display notification "Claude CLI login expired; GitHub-dispatched work is stuck. Run claude auth login in a terminal." with title "Claude issue poller" sound name "Basso"' 2>/dev/null
  fi
}
# An issue at MAX_RUNS_DAY (see the top). $4: its starts in the window, $5: the limit.
run_cap() {
  local ref=$1 reason=$2 k=$3 n=$4 cap=$5 free
  # the start that has to leave the window before the count is under the limit again
  free=$(( $(day_starts "$k" | sed -n "$((n - cap + 1))p") + 86400 ))
  printf '%s\t%s\t%s\t%s\n' "$ref" "$n" "$cap" "$free" > "$STARTS/$k.capped"
  case "$reason" in *new-comment*|*mention*) KEEP="${KEEP:-$ref at the run cap with a new comment}";; esac
  [ ! -e "$W/$k.capped" ] || return 0
  touch "$W/$k.capped"
  echo "$(date) run cap: $ref ($reason) had $n runs started in the last 24h (limit $cap), not started; next after $(date -r "$free")" >> "$LOG"
}
fill() {
  local ref reason lc created k runs w n cap
  # a dispatcher being taken over starts nothing that is pending here
  for w in "$D"/work.*; do
    [ -d "$w" ] && [ "$w" != "$W" ] || continue
    while IFS="$(printf '\t')" read -r ref reason; do
      [ -z "$ref" ] || [ -e "$w/$(key "$ref").pid" ] || touch "$w/$(key "$ref").stop"
    done <<<"$P"
  done
  while IFS="$(printf '\t')" read -r ref reason lc created; do
    [ -n "$ref" ] || continue
    k=$(key "$ref")
    if [ -e "$W/$k.pid" ] || [ -e "$W/$k.stop" ] || [ "$(peer_runs "$k")" -gt 0 ]; then continue; fi
    runs=$(cat "$W/$k.runs" 2>/dev/null || echo 0)
    if [ "$runs" -gt 0 ] && [ "$lc" = "$(cat "$W/$k.lc")" ]; then
      echo "$(date) no new Claude comment after the last run, left for next wake-up: $ref" >> "$LOG"
      touch "$W/$k.stop"; continue
    fi
    if [ "$runs" -ge $MAX_RUNS ]; then
      KEEP="${KEEP:-$ref still pending after $MAX_RUNS runs}"; touch "$W/$k.stop"; continue
    fi
    cap=$(max_runs_day); n=$(day_starts "$k" | wc -l | tr -d ' ')
    if [ "$cap" -gt 0 ] && [ "$n" -ge "$cap" ]; then run_cap "$ref" "$reason" "$k" "$n" "$cap"; continue; fi
    [ "$(total)" -lt "$(max_par)" ] || break
    echo "$lc" > "$W/$k.lc"
    start "$ref" "$reason"
  done <<<"$P"
}

# a scan cut short by a rate limit is dropped whole: its runs would only meet the same empty bucket
P=$(pending | order); backing_off && P=
if [ -n "$DRY" ]; then echo "since $SINCE"; [ -e "$FAIL" ] && echo "(gh errors this pass, see run.log)"; echo "${P:-no work}" | cut -f1,2; exit 0; fi
prune_transcripts
if [ -z "$P" ]; then echo "$(date) no work" >> "$LOG"; stamp; exit 0; fi
if ! logged_in; then auth_alert; stamp; exit 0; fi
mkdir -p "$LOGS" && find "$LOGS" -name '*.log' -mtime +30 -delete
# a starts file or .capped marker nobody has written for a day holds nothing inside the 24-hour window
mkdir -p "$STARTS" && find "$STARTS" -type f -mtime +1 -delete
cd "${RUN_DIR:-/tmp}" || exit 1
LAST=$(date +%s); WANT=
fill
PEERN=$(peer_runs); MAXN=$(max_par)
# a scan asked for by the last run to finish still happens after the gap
while [ "$(running)" -gt 0 ] || [ -n "$WANT" ]; do
  sleep $TICK
  FREED=
  reap
  # a slot also frees when the dispatcher being taken over finishes a run, or when max-par goes up
  n=$(peer_runs); [ "$n" -ge "$PEERN" ] || FREED=1; PEERN=$n
  n=$(max_par); [ "$n" -le "$MAXN" ] || FREED=1; MAXN=$n
  [ -z "$NOAUTH" ] || { WANT=; continue; }
  # With the cache a scan got cheap, runs finished seconds apart and the poller once scanned five times in a
  # minute; with the runs' own searches that emptied the 30/minute search bucket. A finished run now asks for
  # a scan, and scans are at least MIN_SCAN_GAP apart.
  [ -z "$FREED" ] || WANT=1
  # with no runs left, a backoff ends this wake-up; launchd starts the next one
  if backing_off; then [ "$(running)" -gt 0 ] || WANT=; continue; fi
  if { [ -n "$WANT" ] && [ $(( $(date +%s) - LAST )) -ge $MIN_SCAN_GAP ]; } \
      || { [ "$(total)" -lt "$(max_par)" ] && [ $(( $(date +%s) - LAST )) -ge $POLL_EVERY ]; }; then
    P=$(pending | order); LAST=$(date +%s); WANT=
    backing_off && P=
    fill
  fi
done
[ -z "$NOAUTH" ] || auth_alert
stamp
