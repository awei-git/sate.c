# Part 3: the denominator

Part 3 tells fifteen incidents. This file says how many tasks ran over the same period, so a
reader can ask how large fifteen is. **The count is partial**: it covers ten of the fifteen
incidents, and it measures tasks, not failures. What is missing, and why, is listed at the end.

Counted on 2026-12-12 (UTC) with GitHub's search and GraphQL APIs, over every repository of the
author's GitHub account, private ones included. Only aggregate counts are published here.

## Where each incident falls

The agents' tasks have been dispatched as GitHub issues carrying an agent-assignment label since
**Oct 2, 2026** (the first such issue was opened at 02:14Z that day; the first issue of any kind on
the account at Sept 18). Before that, tasks lived in the agent's own task records on its
production host.

| # | Started | Window |
|---|---|---|
| 1 | Nov 24 | A |
| 2 | Sept 23 | B |
| 3 | Nov 19 | A |
| 4 | Nov 23 | A |
| 5 | Mar 7 | B |
| 6 | May 9 | B |
| 7 | Apr 7 | B |
| 8 | Dec 3 | A |
| 9 | Dec 10 | A |
| 10 | Nov 19 | A |
| 11 | Sept 24 | B |
| 12 | Oct 28 | A |
| 13 | Nov 20 | A |
| 14 | Nov 10 | A |
| 15 | Oct 26 | A |

- **Window A**, Oct 2 – Dec 11, 2026: from the first dispatched issue to the last event Part 3
  reports. Ten incidents.
- **Window B**, Mar 7 – Oct 1, 2026: before dispatch records exist. Five incidents.

## Window A counts

| What | Count | How it was counted |
|---|---|---|
| Tasks dispatched to agents | **787** | Issues created Oct 2 – Dec 11 that carry any of the four agent-assignment labels (one per route) |
| … to Claude | 620 | Same, one label |
| … to the orchestrator | 119 | Same, one label |
| … to GPT | 33 | Same, one label |
| … to the DeepSeek worker | 19 | Same, one label (4 issues carry two route labels, so the rows sum to 791) |
| Repositories those tasks were in | 9 | Distinct repositories among the 787 |
| All issues | 961 | Issues created in the window, labelled or not |
| Pull requests | 766 | Pull requests created in the window |
| Claude worker runs | 2,165 (Nov 1 – Dec 11 only) | Run transcripts on the dispatch machine; October has 4, so October's runs were not kept there and are not counted |

**Ten incidents against 787 dispatched tasks is 1.3 percent, about one told incident per 79
tasks.** Read it as scale, not as a failure rate: the fifteen were chosen to be told, not found by
a count of every failure, and not every incident sits inside one dispatched task (the poller that
hung in #12 is the dispatcher itself).

### What the task records say about tasks that did not go straight through

No record marks a task as failed. The nearest signal is the state labels each issue passed
through, read from the label events in each issue's timeline (not from its labels today):

| Of the 787 | Count | Share |
|---|---|---|
| Ever labelled blocked (the agent could not continue) | 51 | 6.5% |
| Ever labelled blocked, awaiting input or awaiting approval | 157 | 19.9% |
| Closed as not planned | 11 | 1.4% |
| Still open on Dec 12 | 130 | 16.5% |
| Ever labelled completed | 549 | 69.8% |

Neither share bounds failures. Blocked includes tasks that waited on a permission or a decision
and then went ahead, and a task can go wrong and still be labelled completed (#9). 44 tasks never carried a state label. Two issues have more than 100 label events;
their first 100 were read.

## What could not be counted

- **Window B (five incidents: #2, #5, #6, #7, #11).** Those tasks were recorded on the agent's
  production host. This count was made without access to that host, so Window B has no
  denominator here. A development copy holds 132 task folders; it is a fragment of an unknown
  share and is not used.
- **A failure rate.** It needs a per-task outcome (done, done wrong, not done) that no record
  holds. Labels show state, and a completed label has been set on work that still needed answers
  (#9).
- **Label history.** A task whose assignment label was later removed is not counted. Deleted or
  transferred issues are not counted.
- **October's worker runs**, as above.

## How to repeat it

```text
GitHub search, issues:  user:<account> is:issue created:2026-10-02..2026-12-11
                        user:<account> is:issue label:<route1>,<route2>,<route3>,<route4> created:2026-10-02..2026-12-11
GitHub search, PRs:     user:<account> is:pr created:2026-10-02..2026-12-11
GraphQL, per issue:     timelineItems(itemTypes: [LABELED_EVENT]) { label { name } }
```

