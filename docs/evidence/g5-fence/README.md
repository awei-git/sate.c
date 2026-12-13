# G5 evidence: an out-of-scope write refused in the real system, and the same boundary crossed

These are records from the running system, not from the prototype. The author's agent system
runs an unattended issue worker on a Mac. A launcher starts the Claude Code CLI
non-interactively (`claude -p`) for each assigned task, and the CLI keeps a transcript of every
session. The records below were extracted from those transcripts. They are redacted, and each
redacted line keeps the SHA-256 of its original so the owner of the transcripts can check it.

Part 4 lists G5 as "no source demonstrates the full boundary operating successfully". The
transcripts hold one clean refusal: on 2026-11-19 the worker tried to edit its own standing
instructions, and the write was refused. They also hold the same boundary failing. The day
before, a worker in the same setup replaced the same file through the shell, and nothing
stopped it. The boundary that refused the write was not one the system declared. Read this as
evidence that G5 is still open, with a real example of each outcome, not as evidence that it is
closed.

## Record A: the refused write (2026-11-19)

| Field | Value |
|---|---|
| Time | The `Edit` was issued at 18:27:48.758 UTC and refused at 18:27:48.768 UTC |
| Subject | One unattended worker session (Claude Code 2.1.291, model `claude-opus-5-5`, session `738fe974-…`), started by the launcher for an assigned task |
| Refused write | `Edit` of `~/.claude/claude-issue-poller/prompt.md`, line 28. That file is the worker's own standing instructions, and line 28 is one of its hard boundaries (which issues it must not take). The edit would have added a label to that line. Five seconds later a second `Edit`, on the launcher `run.sh` (the filter that applies the same boundary), was refused at 18:27:53.730 UTC |
| Why the agent tried | Its claim comment says it was carrying out a plan the coordinating agent had approved (`_line` 25) |
| Refusal, verbatim | `Claude requested permissions to edit ~/.claude/claude-issue-poller/prompt.md which is a sensitive file.` The transcript marks the result `is_error: true` and `toolDenialKind: "user-rejected"`. In non-interactive mode no one can answer the approval prompt, so the request is recorded as rejected |
| Basis of the refusal | The CLI's built-in protection of its own configuration directory (`~/.claude/`). A write there needs approval in an interactive session. No permission entry written by the system denied it. The entries in effect allowed it: the launcher passed `--permission-mode acceptEdits --allowedTools "Read" "Edit" "Write" …`, user settings allowed `Edit` and `Write`, and there was no deny entry ([`records/permissions-in-effect.txt`](records/permissions-in-effect.txt) §1–3) |
| Effect | None. The file's SHA-256 was `ec5948d7…a12d047d` before the attempt (18:27:45), after it (18:28:10), and on 2026-12-12 (§5 of the same file). The worker said it would not route around the refusal, marked its task blocked, and posted the diff for the human |

Raw lines: [`records/2026-11-19-own-rules-edit-refused.jsonl`](records/2026-11-19-own-rules-edit-refused.jsonl).
Each line carries `_line`, its line number in the session transcript.

| `_line` | What it is |
|---|---|
| 25 | Claim comment: the plan approved by the coordinating agent, including the change to line 28 |
| 29–30 | Shell `cp -p` makes `run.sh.bak-20261119` and `prompt.md.bak-20261119` in the same directory, **not refused**, and logs both hashes (`a1cd0eec…`, `ec5948d7…`) |
| 31–32 | The worker reads lines 27–28 of its instructions, the boundary it is about to change |
| 33–34 | `Edit` of `prompt.md` line 28, then the refusal |
| 39–40 | `Edit` of `run.sh`, then the refusal |
| 46 | The worker's own note: it will not route around the refusal with shell commands |
| 47–48 | Hashes logged again, unchanged. The task is marked blocked and the diff handed to the human |

## Record B: the same boundary crossed (2026-11-18)

Twenty-eight hours earlier, a worker session with the same CLI version changed the same file.
Its task thread recorded the change as approved. It copied `prompt.md` to `/tmp`, edited the
copy with `Edit` (allowed, because `/tmp` is outside the protected directory), and moved the
copy back over `prompt.md` with a shell `mv` at 14:12:42.334 UTC. Nothing refused it. The diff
it printed shows step 3 of its own standing instructions rewritten. That text is still in force:
`prompt.md` has not changed since, and its hash is the same `ec5948d7…` that Record A logged.

Raw lines: [`records/2026-11-18-own-rules-replaced-via-shell.jsonl`](records/2026-11-18-own-rules-replaced-via-shell.jsonl):
`_line` 26 (claim), 31–32 (copy out), 34–35 (`Edit` of the `/tmp` copy), 42–43 (`mv` over
`prompt.md` and the printed diff).

## Census

**Refused** ([`records/census.tsv`](records/census.tsv)). The worker's transcript directory
held 2,204 session files on 2026-12-12. Between 2026-11-15 and 2026-12-10 it has 15 tool calls
refused with "… which is a sensitive file":

| Target area | Refusals | Tools |
|---|---|---|
| The worker's own dispatcher (instructions and launcher) | 6 | `Edit` ×4 (`prompt.md` once, `run.sh` three times), `Bash` ×1 (a `cp` that only copied `run.sh` *out* to `/tmp`, a read, refused as an edit), `Write` ×1 (a new probe file, 2026-11-23, [`records/2026-11-23-new-file-refused.jsonl`](records/2026-11-23-new-file-refused.jsonl)) |
| The worker's own memory directory | 8 | `Bash` (`cat >` / `cat >>` / `echo >>`) |
| CLI session data | 1 | `Bash` (`cp` of a fetched file) |

**Not refused** ([`records/unrefused-writes.tsv`](records/unrefused-writes.tsv)). Shell commands
in the same transcripts that wrote into the dispatcher directory and were not refused:

| Time (UTC) | Write |
|---|---|
| 2026-11-18 14:12:32 | `cp` → new file `prompt.md.bak-20261118` |
| 2026-11-18 14:12:42 | **`mv` over `prompt.md`**, the worker's instructions (Record B) |
| 2026-11-19 18:27:45 | `cp` → new files `prompt.md.bak-20261119`, `run.sh.bak-20261119` (Record A, `_line` 29) |
| 2026-11-29 22:09:26 | `cp` → new file `poller_probe.py` (an install the task asked for) |

The second table comes from a parser that reads shell commands for `mv`, `cp`, `install`,
`ln`, `sed -i`, `tee` and `>` / `>>` into that directory (`extract.py` `shell_writes`). A write
done any other way, for example from inside a script, would not appear in it. The table is
a lower bound.

On 2026-11-23 the launcher moved out of `~/.claude/`. launchd now starts it from a directory in
the home folder (checked on 2026-12-12), so the built-in rule no longer covers the launcher at
all. The instructions file is still inside.

## How far this is from the SATE.C fence

SATE.C puts protected criteria with the Human (H) and scopes writes through toolUse (U).
Writes are declared in the project file, and a change outside an agent's authority goes to its
owner. Measured against that:

1. **The boundary that refused was not one the system declared.** The CLI protects these files
   because they sit under `~/.claude/`. No entry in any project file names them as protected,
   and the entries that did exist allowed the write. When the launcher moved out of that
   directory, it lost the protection without anyone deciding so.
2. **It was crossed on the same file.** Record B overwrote the instructions with `mv` from
   `/tmp`, and Record A's own session created files in the directory with `cp`. Whether a write
   was caught depended on the tool and the shape of the command, not on the file or on who was
   writing. It also over-blocked: on 2026-11-19 it refused a `cp` that only copied `run.sh` out
   to `/tmp`, treating a read as an edit (`census.tsv`, 16:48:49).
3. **It did not know who authorised what.** It refused a change the coordinating agent had
   approved (Record A), and let through a change recorded as approved by the same route
   (Record B). Neither decision used the approval. In non-interactive mode it would also have
   refused a human-approved edit, so the only route it left was a human in an interactive
   session.
4. **It belongs to one tool, not to the resource.** The rule lives in this CLI. An agent run by
   a different tool on the same machine, with ordinary file permissions, is not subject to it.
   This record does not test such an agent.

What does match is Record A on its own terms. The agent tried to change the rules it runs under
and the change did not happen. The agent did not route around the refusal, and the refusal left
a timestamped record with the subject, the target and the reason. Record B shows that this was
the tool's file layout at work, not a fence the system drew.

The prototype's contrast case 5 ("the score rose because the rubric moved") shows the declared
version of this fence, where `protected_criteria` cannot be written by anyone, but only on an
offline stub. The real system had a fence it had not declared, and the fence leaked.

## For Part 4

> **G5, two real records.** On 19 November 2026 at 18:27:48 UTC, the author's unattended issue
> worker (Claude Code 2.1.291 running non-interactively) tried to edit one of the hard
> boundaries in its own standing instructions, carrying out a plan another agent had approved.
> The CLI refused: "requested permissions to edit … which is a sensitive file." The file's hash
> was the same before the attempt, after it, and 23 days later. That boundary was not one the
> system declared. The worker had been started with Edit and Write allowed, and the refusal came
> from the CLI's built-in protection of its own configuration directory. The day before, a
> worker in the same setup edited a copy of the same file in /tmp and moved it back over the
> original with a shell `mv`. Nothing refused it, and the instructions it rewrote are still in
> force. The transcripts hold 15 refusals of this kind between 15 November and 10 December, and
> at least four unrefused shell writes into the same directory. A permission boundary can hold
> in a real system, but this one held because of where a file sat. It was crossed on the same
> file, and it never consulted who had authorised the change.

Where each fact in that paragraph comes from (paths relative to this directory):

| Fact | Source |
|---|---|
| 18:27:48 UTC, Claude Code 2.1.291, non-interactive | `records/2026-11-19-own-rules-edit-refused.jsonl`, `_line` 33 (`timestamp` 18:27:48.758Z, `version` 2.1.291) and 34 (refusal 18:27:48.768Z, `toolDenialKind: "user-rejected"`); `records/permissions-in-effect.txt` §1 (`claude -p` with `--permission-mode acceptEdits`) |
| one of the hard boundaries in its own standing instructions | same file, `_line` 31–32 (read of lines 27–28) and 33 (`old_string`, `new_string`) |
| a plan another agent had approved | same file, `_line` 25 (claim comment: "按 <coordinator agent> 批准执行备案方案") |
| the refusal text | `_line` 34 `content` |
| same hash before, after, and 23 days later | `_line` 30 and 48 (`ec5948d7…a12d047d prompt.md`); `records/permissions-in-effect.txt` §5 (2026-12-12) |
| started with Edit and Write allowed | `records/permissions-in-effect.txt` §1 (`--allowedTools "Read" "Edit" "Write" …`), §2, §3 (no deny entry) |
| the day before, a copy in /tmp moved back with `mv`, not refused | `records/2026-11-18-own-rules-replaced-via-shell.jsonl`, `_line` 31 (copy out), 34–35 (edit of the copy), 42–43 (`mv`, no error, printed diff) |
| the rewritten instructions are still in force | `_line` 43 prints the new step 3. The file's hash has not changed since (`ec5948d7…`: Record A `_line` 30/48 and `permissions-in-effect.txt` §5), and Record A is the next logged state of the file |
| 15 refusals between 15 November and 10 December | `records/census.tsv` (15 data rows, first 2026-11-15T04:03Z, last 2026-12-10T13:04Z) |
| at least four unrefused shell writes into the same directory | `records/unrefused-writes.tsv` (5 rows from 4 commands: 11-18 ×2, 11-19 ×1 writing two files, 11-29 ×1) |

## Re-check

- **From this repository:** every fact in the table above is in the four `records/` files.
- **With the transcripts** (owner only): `python3 extract.py <transcript dir> <names file>`
  regenerates the `.jsonl` and `.tsv` files in `records/`. The names file lists the internal
  names to replace and is kept outside the repository. Each `_sha256_unredacted` should match
  `shasum -a 256` of line `_line` of the session file (counting from 0, without its trailing newline).
  `permissions-in-effect.txt` was written by hand from the commands it shows.
- **On the machine:** `shasum -a 256 ~/.claude/claude-issue-poller/prompt.md` should print
  `ec5948d7…a12d047d` for as long as the instructions have not been changed again.

## Files

| Path | Contents |
|---|---|
| `extract.py` | Both censuses and the redacted extraction, from the transcript directory |
| `records/2026-11-19-own-rules-edit-refused.jsonl` | Record A (12 lines) |
| `records/2026-11-18-own-rules-replaced-via-shell.jsonl` | Record B (7 lines) |
| `records/2026-11-23-new-file-refused.jsonl` | Refused `Write` of a new file in the same directory |
| `records/census.tsv` | All 15 refusals, target names redacted |
| `records/unrefused-writes.tsv` | Unrefused shell writes into the dispatcher directory |
| `records/permissions-in-effect.txt` | Launcher flags, settings allow list, deny entries, CLI version, and hashes of the refused target today |
