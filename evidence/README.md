# Evidence archive

Every incident an essay tells keeps the files its numbers come from here, in this repository, next
to the text. Part 3 lost two of them before this rule existed: the comparison scripts behind
`INC-copied-labelled-new` ("were not committed and no longer exist") and the result files behind
`INC-one-look-convergence` ("are gone"). Neither number can now be re-run. This rule exists so the
next incident does not lose its evidence the same way (R-1212).

## The rule

1. **One directory per incident**, named by the incident's stable ID:
   `evidence/part3/<incident-id>/`, e.g. `evidence/part3/INC-ghost-worker/`. The ID, not the
   number, names it, so reordering the essay moves nothing.
2. **Same change as the text.** A pull request that adds or changes an incident's numbers adds or
   changes its evidence in the same pull request. Text that cites a count, a time, a quote or a
   script result without the file behind it is not ready to merge.
3. **A `MANIFEST.md` in every directory**, one row per file:

   | Column | What it holds |
   |---|---|
   | `file` | Path inside the directory, or `—` for a file that is not here |
   | `supports` | The claim in the essay it backs, quoted or named ("57 items", "19.6 hours") |
   | `origin` | The kind of record (dispatch timeline, run log, script, result file, figure data) and when it was captured |
   | `sha256` | Of the file as committed, or of the original if it is held privately |
   | `status` | `archived`, `held privately`, `lost` or `pending` |
   | `redaction` | What was removed before commit, or `none` |

4. **What goes in.** The scripts that produced a number, with their inputs or a pointer to them;
   the result files they wrote; log and timeline excerpts that show the times the text gives; the
   data behind each figure. Prefer the raw output to a summary of it.
5. **This repository is public.** Before commit, remove personal email addresses, home addresses,
   family details, credentials and tokens, internal repository names, internal issue and pull
   request numbers, and links into internal systems. Replace a name with its role, as the essays
   do. Record each removal in `redaction`.
6. **When a file cannot be published** (it cannot be redacted without losing what it shows, or it
   is larger than 5 MB), keep it in the private archive, list it with its SHA-256 and
   `held privately`, and commit an excerpt if one can be made safe.
7. **When a file is lost**, list it as `lost` with what it was and when it was last known to
   exist, and the essay says so in the incident itself. A lost file is never replaced by a
   reconstruction without saying so.
8. **The essay points here.** Each incident ends with one line,
   `- **Evidence files:** \`evidence/part3/<incident-id>/\``, followed by the state of the archive
   in parentheses until it is complete. `tools/check_samples.py` fails if an incident has no such
   line or the directory has no `MANIFEST.md`.

Later parts follow the same layout under `evidence/part<n>/`.

## Contents

| Path | What it is |
|---|---|
| [`mira-metrics-2026-12-14.md`](mira-metrics-2026-12-14.md) | How much work the system did in November 2026: issues, tasks routed to agents, pull requests, posts; sources and what was not counted |
| [`part3/denominator.md`](part3/denominator.md) | How many tasks ran while Part 3's incidents happened: counts, method, and what could not be counted |
| `part3/<incident-id>/MANIFEST.md` | One placeholder per Part 3 incident. All fifteen are `pending`: the files were not archived when the essay was written |
