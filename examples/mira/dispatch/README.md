# dispatch

A GitHub-issue dispatcher for Claude Code. A launchd job wakes the poller every 15 minutes; the poller finds issues waiting on Claude and starts one `claude -p` run per issue, up to a parallel limit. Issues and comments are the queue and the audit trail; there is no other server.

| Path | What it is |
|---|---|
| `poller.sh` | The dispatcher (bash, macOS). Lock with stale-holder takeover, REST issue lists with ETag/304 caching, an incremental per-issue cache, rate-limit backoff, dispatch rules in jq, exec-config routing (model and effort per issue), a park/wait registry, run receipts posted back to the issue, transcript retention. `MAX_PAR` (12) runs at once, `MAX_RUNS` (3) per issue per wake-up, `MAX_RUNS_DAY` (24) per issue in any 24 hours across wake-ups, every external call time-boxed. |
| `launch.sh` | The launchd entry. Fetches the default branch into a dedicated clone and runs `poller.sh` from it, so changing the poller means merging a pull request. A busy dispatcher keeps its open file; a copy that does not parse is never installed. |
| `poller_probe.py` | Dead-man's switch run as a separate job: judges the poller from its log, lock, stamp and run-cap markers (`dead`, `hung`, `stamp_stuck`, `auth`, `run_cap`) and opens, updates and closes one incident issue. |

Configuration comes from the environment: `GITHUB_OWNER` (required: the user or organisation whose issues are dispatched), `POLLER_DIR` (state, default `~/.claude/claude-issue-poller`), `POLLER_HOME`, `POLLER_REPO`, `POLLER_BRANCH`, `POLLER_SRC` for `launch.sh`, and `POLLER_PROBE_REPO` (or `--repo`) for the probe. Credentials are whatever `gh` and `claude` already use; nothing here reads token files.

Two limits can be changed without touching the script, by writing a number to a file in the state directory: `max-par` (runs at once) and `max-runs-day` (runs per issue in 24 hours; `0` turns the cap off). Both are read at every fill.

Dispatch rules, in short: an issue labelled `agent/claude` runs when it is `queue/ready`, newly assigned, left mid-claim, or has a new non-Claude comment. Other issues run only when a comment names Claude (`@claude`, "assign ... Claude"). Claude's own comments start with a hidden `<!-- claude -->` marker; the poller's receipts carry `<!-- claude-receipt -->` and count as nobody's comment.

## Tests

From the repository root:

```
pytest dispatch/tests
```

`test_poller_run.py` drives `poller.sh` end to end against fake `gh`, `claude` and `osascript` binaries. The script uses BSD `date`, so those tests run on macOS only (about three minutes); the syntax and exec-config parser tests run anywhere with `jq`. `test_poller_launch.py` uses a local bare repository in place of GitHub and needs `git` and `perl`.
