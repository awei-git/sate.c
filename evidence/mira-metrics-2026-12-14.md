# Mira in November 2026: how much work ran

How much work the system the essays describe did in one calendar month, counted from its GitHub
records. Only aggregate counts are published; the repositories are private and are named here by
what they hold.

- **Period:** November 1–30, 2026, in UTC.
- **Counted:** 2026-12-14 (UTC), with GitHub's search API and, for the first table, again from the
  full issue and pull request lists of each repository. Both methods gave the same numbers.
- **What a number can say.** Tasks are dispatched to agents as GitHub issues carrying an
  agent-assignment label, one label per route, since Oct 2, 2026 ([`part3/denominator.md`](part3/denominator.md)).
  The agents and the human use the same GitHub account, so the records cannot say who opened an
  issue or wrote a pull request. A count of issues is a count of tasks, not of tasks done by an
  agent alone.
- **Closed** means the issue's current close time falls in November. An issue closed in November
  and reopened later is not counted.

## Four repositories: the agent platform, evals, the video channel, the content studio

These are the four repositories the starting figures (below) were taken over.

| What | Count | How it was counted |
|---|---|---|
| Issues opened | **297** | `is:issue created:2026-11-01..2026-11-30`, the four repositories |
| … carrying an agent-assignment label | 296 | the same, with any of the route labels; one issue carries none |
| … routed to Claude | 286 | the same, one label (labels overlap, so the routes do not sum to 296) |
| … routed to GPT | 11 | the same, one label |
| … routed to the orchestrator | 4 | the same, one label |
| … routed to the DeepSeek worker | 2 | the same, one label |
| Issues closed | **268** | `is:issue closed:2026-11-01..2026-11-30` |
| … closed as completed | 262 | close reason `completed` in the issue lists; the other 6 were closed as not planned |
| Pull requests merged | **215** | `is:pr merged:2026-11-01..2026-11-30` |

Per repository (opened / closed / merged): agent platform 230 / 218 / 150; evals 23 / 13 / 35;
video channel 31 / 29 / 25; content studio 13 / 8 / 5.

## Every repository of the account

| What | Count | How it was counted |
|---|---|---|
| Issues opened | 464 | `user:<account> is:issue created:2026-11-01..2026-11-30` |
| … carrying an agent-assignment label | 460 | the same, with any of the route labels |
| … routed to Claude | 410 | the same, one label |
| … routed to GPT | 40 | the same, one label |
| … routed to the orchestrator | 24 | the same, one label |
| … routed to the DeepSeek worker | 2 | the same, one label |
| Repositories those issues were in | 9 | distinct repositories among the 464 |
| Issues closed | 541 | `user:<account> is:issue closed:2026-11-01..2026-11-30` (more than were opened: November closed October's backlog too) |
| Pull requests merged | 303 | `user:<account> is:pr merged:2026-11-01..2026-11-30` |

Labels are as they stood on the counting day; a label changed after November counts as it is now.

## Published writing

| What | Count | Source |
|---|---|---|
| Posts on the essays' Substack dated in November 2026 | 1 (Nov 27) | the publication's public RSS feed, read 2026-12-14; the feed reaches back to May 2026, so November is not cut off |

## The starting figures, checked

The counts above began from an audit made on 2026-12-05. What became of each of its figures:

| Figure in the audit | Here | Why |
|---|---|---|
| 298 issues opened | 297 | recounted twice, both 297; the difference of one is not explained |
| 269 issues closed | 268 | recounted twice in UTC, both 268 (269 if November is taken in UTC−5) |
| 215 pull requests merged | 215 | matches |
| 3 Substack long-form posts | 1 | the public feed has one November post; the other two were not found |
| 2 public videos on the video channel | not published | not checked: the channel's public listing was not read |
| 0 tech-blog posts | not published | not checked: where the tech blog is published was not established |
| Monthly subscription cost, as a floor | not published | not checkable from any public or GitHub record; API and cloud spend were never counted |

A figure that could not be checked is left out here and in the README, not estimated.
