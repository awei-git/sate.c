# Runtime survival

An agent that improves itself first has to stay alive. The on-premises runtime was a single Python process that ran a cycle every 30 seconds: dispatch phone requests, run the writing pipeline, fetch feeds, write the journal. [`runtime/survival_kernel.py`](../runtime/survival_kernel.py) is the supervisor that ran it from June to October 2026, when production moved to AWS and systemd took over the same duties.

## Failure modes it is built against

Each rule in the kernel answers one way a long-running agent loop dies or, worse, appears alive while doing nothing.

| Failure mode | Rule |
|---|---|
| One broken import in a leaf module takes down the whole loop | Fault isolation: the cycle runs in a child process, and the supervisor survives anything the child does |
| A preflight that only byte-compiles files passes even when an imported name no longer exists | Loading preflight: `import` the entry module in a throwaway subprocess before each cycle; a failure skips the cycle and is recorded |
| A child hangs on a network call and the loop freezes | Every cycle runs under a time budget in its own session; on timeout the whole process group gets `SIGKILL` |
| Subprocesses started by the agent outlive their parent and accumulate for weeks | Each tick reaps leaked worker processes older than a threshold |
| A recovery script stashes uncommitted work and reverts to a broken commit | The supervisor never touches git |
| A heartbeat file that cannot distinguish alive from dead | Every cycle writes a truthful `supervisor.json` (status `ok`, `degraded`, `preflight_failed` or `crash_backoff`, the last cycle's exit code and duration, consecutive failures) and appends to `run_ledger.jsonl` |
| A crash loop burns resources | After five consecutive failures the supervisor reports `crash_backoff` and switches to a long sleep between attempts |

The kernel uses only the standard library, so it cannot be broken by the dependency problems it is meant to survive. The chaos tests in [`runtime/tests/`](../runtime/tests/) spawn real processes: a child that fails to import, one that hangs while its own grandchild sleeps (both must be killed), one that crashes, and repeated failures that must move the status to degraded and then to backoff. One test reads the kernel's source to check that it never invokes git.

## Definition of done

The kernel came with a rule that outlived it: a feature is done when a trace from a live run shows it working. A passing unit test or a clean build is a prerequisite, not evidence.

## On AWS

Production workloads are systemd `oneshot` units with start timeouts, resource limits and read-only containers (see [deployment](deployment.md#the-host)); the dispatcher wraps every external call in an alarm (see [coordination](coordination.md#the-dispatcher)). The supervisor's rules carried over; the supervisor itself was no longer needed.
