# runtime

`survival_kernel.py` is the supervisor that keeps the agent's main loop alive. It is stdlib-only and imports nothing from the app, so an import error in the app cannot take the supervisor down with it.

Each tick it:

1. reaps leaked detached LLM subprocesses older than a threshold (matched by a command-line substring, `codex exec` by default);
2. imports the app module in a throwaway interpreter, so module-level import drift is caught before a cycle starts;
3. runs one app cycle as a time-boxed child in its own session and SIGKILLs the whole process group on overrun;
4. writes `supervisor.json` (status, last cycle, consecutive failures) and appends to `run_ledger.jsonl`;
5. after repeated failures, alerts and backs off. It never runs `git stash` or any other version-control command.

```
python3 runtime/survival_kernel.py --self-test --app-dir /path/to/app
python3 runtime/survival_kernel.py --once --app-dir /path/to/app --alert-dir /path/to/bridge/users/default/items
python3 runtime/survival_kernel.py            # supervised loop
```

Flags and environment variables (flag wins): `--app-dir` / `KERNEL_APP_DIR` (cwd), `--state-dir` / `KERNEL_STATE_DIR` (`<app dir>/data/state`), `--log` / `KERNEL_LOG` (`<tmpdir>/survival-kernel.log`), `--alert-dir` / `KERNEL_ALERT_DIR` (unset: alerts are only logged), `--reap-match` / `KERNEL_REAP_MATCH` (empty disables the reaper). Tunables: `KERNEL_APP_MODULE`, `KERNEL_TICK`, `KERNEL_CYCLE_BUDGET`, `KERNEL_PREFLIGHT_BUDGET`, `KERNEL_REAP_AGE`, `KERNEL_MAX_CONSEC_FAIL`, `KERNEL_BACKOFF_SLEEP`.

## Tests

```
pytest runtime/tests
```

The chaos tests spawn real processes: a fake app that fails to import, one that hangs with a grandchild in its process group, one that crashes, and a leaked process for the reaper to kill.
