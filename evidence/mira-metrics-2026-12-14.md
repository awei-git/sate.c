# Mira in operation: counts as of 2026-12-14

How much work runs through Mira, in numbers anyone with access to the sources can count again.
Each number has its source, what was counted, and when it was counted. A number that could not be
counted again from its source is not here; what was left out, and why, is at the end.

These are counts of activity, not of quality: an issue closed is not a task done well, and a pull
request merged is not a change that held.

## Work tracked on GitHub

Mira's agents take their work from GitHub issues and deliver it as pull requests, in repositories
under one GitHub account, most of them private. The counts are over every repository the account
owns. They were taken with the GitHub search API on 2026-12-14 (14:40–14:50 UTC); date ranges
are UTC days, inclusive.

| Month | Issues opened | Issues closed | Pull requests merged | Repositories with an issue opened |
|---|---|---|---|---|
| 2026-10 | 402 | 156 | 256 | not counted |
| 2026-11 | 464 | 541 | 303 | 9 |

The queries, run as `GET /search/issues` with `q=` (and `total_count` read from the reply):

| Count | Query |
|---|---|
| Issues opened | `user:<account> is:issue created:<first>..<last>` |
| Issues closed | `user:<account> is:issue closed:<first>..<last>` |
| Pull requests merged | `user:<account> is:pr is:merged merged:<first>..<last>` |
| Repositories, 2026-11 | the issues-opened query, every result page read, distinct repositories counted |

What the counts include, and do not:

- **One identity.** Every agent and the human file and merge under the same account: all 303
  pull requests merged in November were opened by it, and so were all 364 of the first 364
  November issues read (the remaining 100 were not read: the search API's rate limit was
  reached). So these counts are the account's, and do not separate an agent's work from the
  human's.
- **Closed is not done.** "Closed" counts every close, including issues closed as not planned or
  as duplicates, and issues opened in earlier months. That is how November closed more than it
  opened.
- **Counts move.** An issue that is reopened and closed again later leaves the month it was first
  closed in; an issue moved to another repository or deleted leaves the count. A count taken on
  another day can differ by a few.

## Published writing

| Month | Long-form posts on the Substack | Source |
|---|---|---|
| 2026-09 | 3 | the publication's public archive, `GET https://uncountablemira.substack.com/api/v1/archive?sort=new&limit=12`, read 2026-12-14; posts counted by `post_date` (UTC), all `type: newsletter`, `audience: everyone` |
| 2026-10 | 4 | same |
| 2026-11 | 1 | same |
| 2026-12, to the 14th | 3 | same: Parts 1–3 of the SATE.C series |

The archive lists what is published today. A post that was published in a month and later taken
down is not in it.

## Left out

| What | Why |
|---|---|
| Cost (subscriptions, model spend) | not decided for publication |
| Public videos of the podcast | no public listing was found that could be counted again here |
| Technical blog posts | not counted: no public listing was checked for this file |
| Issues and pull requests per repository, or per agent | most repositories are private, and the account does not tell agents apart (above) |
| December's GitHub counts | the month is not over |
