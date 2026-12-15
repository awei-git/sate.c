# Coordination: GitHub as the task bus

All work, including work done by agents for agents, is expressed as GitHub issues. Issues are durable, searchable and readable by humans and agents alike, and they already come with labels, comments, pull requests and an audit trail. Mira adds a small protocol on top and a dispatcher that turns pending issues into agent runs.

## Participants

| Participant | Role | Where it runs |
|---|---|---|
| Owner | Writes intent, makes high-stakes calls, approves protocol changes | Anywhere |
| Orchestrator agent | Breaks work down, assigns it, follows up, accepts or returns deliveries | Separate VM |
| Claude Code workers | Implementation, design documents, reviews | Started by the dispatcher in this repository |
| Codex | Implementation and pull-request review | Local app, up to 3 concurrent tasks |
| Low-cost model workers | Tagging, summaries, code drafts | Small workers with issue-only permissions |

## The protocol

### Labels

- Each issue carries exactly one route label, `agent/<name>`, naming who should do it. The title prefix must match it.
- Progress is tracked with exactly six state labels: `queue/ready`, `queue/running`, `queue/completed`, `queue/blocked`, `queue/awaiting-input`, `queue/awaiting-approval`.
- Only the executing agent changes state labels. The orchestrator reads them and never sets them on an agent's behalf.

### Claiming and delivering

- A claim is a comment whose first line is the agent's hidden marker (for example `<!-- claude -->`) and which names the task. Without the marker, the issue is not claimed. Markers make authorship machine-checkable even when every participant posts from the same account.
- The orchestrator's own comments begin with its own signature, never with a worker's, so a dispatcher can never mistake an assignment for a delivery.
- On claim the agent sets `queue/running`; on delivery `queue/completed`; when stuck `queue/blocked` with the reason written in the issue.

### Timing

- An assignment should be claimed within one hour. After an hour the orchestrator re-pings, which re-triggers the dispatcher; after two hours it escalates to the owner with a diagnosis (labels, dispatcher, environment).
- A claimed item silent for 24 hours gets a follow-up: the agent either replies or declares what blocks it. Chasing an agent never becomes the owner's job.

### Dispatcher duties

Each agent's dispatcher must:

1. scan and claim only issues in the canonical label set;
2. put a timeout on every external call;
3. make liveness observable: an agent with `queue/ready` work and no activity for two hours is treated as offline and reported, not as idle;
4. never advance its scan timestamp after a GitHub error: a failed scan counts as no scan.

### Low-cost workers

- Low-cost model workers take only issues whose body contains a structured task block naming the task kind and the data class.
- They refuse anything whose data class is not `public`, and they never send such content to a model.
- They have issue permissions only, no merge rights, and a hard monthly budget. When the budget runs out they post a notice, mark the issue `queue/blocked` and stop taking work for the round.
- A worker that may change code edits a sandboxed copy of the repository without `.git` or credentials. The worker itself commits, pushes a branch and opens a pull request; it never merges.

## The dispatcher

[`dispatch/poller.sh`](../dispatch/poller.sh) is a bash program started by the OS scheduler. Each wake:

1. **Scan.** Two REST issue lists, narrowed to the account owner, find candidate issues. Each list is requested with `If-None-Match`; an unchanged page returns `304 Not Modified`, which GitHub does not count against the rate limit, and the cached copy is used. Per-issue JSON is refetched only when `updatedAt` changes. The scan used to use `gh search`, which sends no ETag and exhausted the API budget.
2. **Decide.** A jq predicate classifies each issue as pending for one of these reasons: ready in queue, newly assigned and never answered, claimed but not delivered, new comment since the worker's last comment, or worker named in a comment. The reasons go into the worker's prompt so it can prioritise.
3. **Run.** Each pending issue gets its own headless `claude -p` process, with model and effort taken from the issue when specified, up to `MAX_PAR` (default 12) at a time. Freed slots are refilled after a rescan.
4. **Bound.** Every `gh` call runs under a 90-second alarm; each worker run has a 4-hour limit. A pid lock prevents two dispatchers, and a stale lock is taken over. An issue is run at most `MAX_RUNS` (3) times per wake, and a rerun requires that the previous run left a new worker comment. Across wakes an issue is started at most `MAX_RUNS_DAY` (24) times in any 24 hours: the start times are kept per issue, and an issue at the cap is not started again until the window frees, with one log line per wake and a marker the liveness probe reports.
5. **Record.** Every run writes a line to `run.log` and a per-issue log. A run that left a worker comment in the thread also gets an execution receipt in the thread, with the model and effort the CLI actually used; a run that posted nothing gets none. Issues that are waiting on an external signal are parked in a registry instead of being re-run every wake. An expired agent login raises an alert.
6. **Advance.** The scan timestamp moves only after a clean pass. A `gh` error, a non-zero worker exit or a remaining backlog leaves it in place, so nothing is silently dropped. An issue held back by the 24-hour cap leaves it in place only when it is waiting with a new comment, the one reason that is found by comparing with the timestamp; every other reason is found again from the issue's labels and comments.

[`dispatch/launch.sh`](../dispatch/launch.sh) fetches the dispatcher from the repository's default branch at each start, so a merged change takes effect at the next wake without a manual install. [`dispatch/poller_probe.py`](../dispatch/poller_probe.py) checks liveness from the outside. Every wake appends to `run.log`, so its modification time is the heartbeat. The probe reports `dead` (no live dispatcher and a stale heartbeat), `hung` (the lock holder is alive but the heartbeat is older than the longest allowed run), `stamp_stuck` (the scan timestamp has not moved for a day), `auth` (a recent login alert) and `run_cap` (an issue was held back by the 24-hour run cap within the last two hours).

The tests replace `gh` and `claude` with fake binaries and exercise the scheduling, timeout and timestamp rules without network access.

### Failure modes the rules came from

- A single `gh` call without a timeout hung on the network for most of a day. The OS scheduler does not start a second copy while one is alive, so no issue was scanned until it was killed. Hence the alarm on every call and lock takeover.
- Advancing the scan timestamp after a partial run dropped the rest of the batch. Hence "advance only on a clean pass".
- Worker comments were recognised by a text prefix that the orchestrator also used. Hence the hidden first-line marker.
- The per-wake run limit did not bound a day: an issue whose pending condition never cleared was started at every wake, once over a hundred times in a day. Hence the 24-hour cap per issue.

## Review

- A pull request is reviewed by a different model from the one that wrote it: Codex reviews Claude's pull requests and the reverse.
- Skills, the reusable instruction files agents load, need a cross-model review and the owner's merge.
- Review is a convention enforced by the dispatcher's instructions and the acceptance checklist below, not by branch protection.

## Acceptance checklist

Assignments carry a stakes level:

- **A:** fully delegable; delivery needs evidence only.
- **B (default):** the work is delegated, the judgment is not.
- **C:** reasoning must not be delegated: money, publishing in the owner's name, long-term personal decisions, irreversible operations. The agent delivers evidence and the counter-case; the owner decides.

Before assigning, the orchestrator states the hypothesis, the intent (goal, audience, out of scope, definition of done), how the result will be verified and what would falsify it. An executing agent may return an assignment that is missing any of these.

Every delivery carries:

1. evidence first, summary second;
2. a list of decisions made;
3. what was checked and what was not;
4. a self-review answering "what did I miss?";
5. any stopgap explicitly labelled as one. An unlabelled stopgap counts as a false completion.

Acceptance means the orchestrator reads the evidence before the summary, traces two or three points back to the source, and turns every rejection into a configuration change, a test or an evaluation case. When the queue grows faster than the orchestrator can accept work, it stops assigning until the queue is cleared.
