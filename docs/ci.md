# CI, and how a red run reaches the owner

## What runs, and when

[`.github/workflows/check.yml`](../.github/workflows/check.yml) runs on every push and pull
request, every Monday at 06:17 UTC, and by hand (`workflow_dispatch`). The weekly run catches a
change from outside the repository, such as a new PyYAML or runner image, that no commit would
trigger.

| Job | What it runs |
|---|---|
| `check (Python 3.10)`, `check (Python 3.12)` | the sample checker and its fixture self-test, quotations against their sources, citations into the two public architecture repositories at pinned commits, project files against the template and against the code they describe, the prototype's tests (`pytest`), figure text against its source |
| `package` | builds the sdist and the wheel; installs the wheel into an empty environment and runs `satec`; runs the README quickstart as written, in a fresh clone of the commit (`tools/run_quickstart.py`); keeps the built files as the run's artifact |

The badge at the top of the README shows the latest run on `main`.

## A red run on main

[`.github/workflows/ci-alert.yml`](../.github/workflows/ci-alert.yml) runs after every `check`
run on `main` (a push or the weekly run; pull requests are left out) and calls
[`.github/scripts/ci-alert.sh`](../.github/scripts/ci-alert.sh):

| `check` ended | An issue titled "CI is red on main" is open | Then |
|---|---|---|
| failure, timed out, or did not start | no | open it, labelled `bug`, assigned to the repository owner, with the commit and the run's link |
| the same | yes | add the run to it as a comment |
| success | yes | comment "Green again" with the run's link, and close it |
| success | no | nothing |
| cancelled or skipped | either | nothing |

The owner is notified because the issue is assigned to them: GitHub sends assignment
notifications on the web and, by the owner's notification settings, by email and on mobile.
There is one issue per red period, however many runs fail in it, and the issue records when main
went red, every red run, and when it went green.

Why an issue: it stays open until main is green again, which a failure email does not; anyone
reading the repository can see that main is red and since when; and it covers the weekly run,
which nobody pushed and whose failure email, if any, goes only to whoever last edited the
schedule.

A pull request's red run is shown on the pull request itself and is not alerted.

## Limits

- `ci-alert` uses the workflow token with `issues: write` and nothing else.
- `workflow_run` fires only for workflow files on the default branch, so a change to
  `ci-alert.yml` takes effect after it is merged.
- If `ci-alert` itself fails, the failure shows only in the Actions tab.
- `DRY_RUN=1 .github/scripts/ci-alert.sh`, with the variables the workflow sets, prints what it
  would do and changes nothing.
