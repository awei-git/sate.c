# Notes on `merge-conflicts` Acceptance Cases

All 26 cases in `bench/case1/merge-conflicts-cases.json` (6 `clean`, 9 `conflict`, 5 `missing`, 6 `base_changed`) were derived by hand from `bench/case1/merge-conflicts.md` and `bench/case1/README.md`. **No `git` commands (`git diff --no-index`, `git apply --check`, `git merge-file`) were run to verify them**; every expected output should be checked with `git` when the runner is assembled.

---

## 1. Ambiguities, Omissions, and Tensions in the Contract

1. **`drop` schema cannot express multiple missing arguments.**
   - Exit 2 specifies checking `<base>`, `<ours>`, `<theirs>` in order and naming the first missing argument, which requires cases where two arguments are absent at once.
   - However, the case schema only specifies `"drop": "base" | "ours" | "theirs"` (a single string). In `missing-base-and-ours` and `missing-ours-and-theirs`, `"drop"` is written as a JSON array (`["base", "ours"]` and `["ours", "theirs"]`); the test harness will need to accept either a string or a list.

2. **Wrong path types vs. absent paths on exit 2.**
   - The CLI contract defines exit 2 as "`<base>` is not a folder, `<ours>` is not a file, or `<theirs>` is neither", which includes passing a regular file as `<base>` or a directory as `<ours>`.
   - `"drop"` only describes removing an input ("the argument that is not there"), so the schema cannot represent wrong-type arguments.

3. **CLI argument strings vs. logical slot names in `expect`.**
   - For exit 2 (`"what"`) and exit 3 (`"diff"`), the CLI contract says to print the argument *as it was given* on the command line, whereas the case schema uses fixed slot names (`"base" | "ours" | "theirs"` and `"ours" | "theirs"`). The harness must map those slot names to the actual paths it passes to `conflicts.py`.

4. **Slight wording tension on delete-vs-modify `regions`.**
   - Under "What it works out", the contract states a delete-vs-modify path conflicts as "one region, the whole file on the side that still has it".
   - Under "What it prints", it states `regions` are always in `ours`' version of the file and "a file that is gone on `ours`' side is `[1, 0]`" (matching `README.md`).
   - Reading only the first sentence could mislead an implementer into reporting `[1, len(theirs)]` when `ours` deletes and `theirs` edits.

5. **Both sides deleting the same path.**
   - The contract says "two versions that are the same never conflict" and, for `theirs_as: folder`, "a file on one side only counts as changed". It does not explicitly confirm whether two-sided deletion appears in `compared` with no conflict (both versions absent) or is handled differently.

6. **Empty (0-byte) diff files.**
   - If a side changes no paths (`{}`), `git diff --no-index` produces an empty diff file. `git apply --check` can reject an empty file (`error: unrecognized input`), so the contract leaves unspecified whether a 0-byte diff should exit 0 (`compared: []`) or exit 3 (`does_not_apply`, and with what `path`).

7. **Whole-diff vs. compared-only validation on exit 3.**
   - Exit 3 says `git apply --check` refuses a diff (`<ours>` first), which implies validating the entire diff regardless of which paths are in `compared`.
   - Under "What it works out", however, diffs are described per path and only shared paths are compared. An implementer who filters a diff down to `compared` paths before applying would miss failures on paths changed by only one side.

8. **Exit 3 edge cases not explicitly listed.**
   - The parenthetical "(a hunk does not match, the diff changes a path the base lacks, or creates one the base has)" omits deleting a path absent in `shown_base` or deleting a path whose content in `shown_base` differs, even though `git apply --check` refuses those too.
   - "The first path of it that does not apply" assumes a consistent ordering (diff order, which `git diff --no-index` emits lexicographically) and does not specify behavior if `git apply --check` rejects a diff without naming a path.
   - For `class: "base_changed"` combined with `theirs_as: "folder"`, the schema does not state whether the `theirs` folder overlays `base` or `shown_base`.

9. **Non-text / binary files.**
   - `merge-conflicts.md` puts "files that are not text are left out" in the paragraph about merging each compared path, whereas `README.md` rule 3 says "Modes and files that are not text are not compared." It is ambiguous whether binary paths belong in `compared` (without conflict) or are omitted from `compared` too.
   - "Not text" is not operationally defined (NUL byte, git's binary heuristic, or UTF-8 decoding), and JSON case strings cannot represent arbitrary non-UTF-8 bytes.

10. **Renames, mode-only changes, and EOF/newline edge cases.**
    - `README.md` notes "A rename is a removal and an addition. Modes and files that are not text are not compared", which `merge-conflicts.md` does not restate. Generating diffs with `git diff --no-index` can emit `rename from`/`rename to` headers depending on local git configuration (`diff.renames`).
    - Neither document explicitly specifies `regions` for an empty `ours` conflict sitting at EOF (presumably `[len(ours) + 1, len(ours)]`) or files without trailing newlines.

11. **`summary` field and region hygiene are unspecified in acceptance criteria.**
    - Exit 0 requires `"summary": "<one sentence>"`, but "The cases that accept it" does not mention checking `summary` (presence, type, or non-emptiness).
    - Acceptance also does not forbid duplicate or overlapping regions in `regions`.

---

## 2. Cases with Lower Confidence (Hand-Derived Without `git`)

Because `git` was not executed in this workspace, **all 26 cases** are hand-derived and should be machine-checked with `git diff --no-index`, `git apply --check`, and `git merge-file`. The specific places where subtle `git` behavior could differ are:

- **`conflict-empty-ours-side`** (`regions: [[4, 3]]`): Hand-traced `git merge-file` when `ours` deletes line 4 (`remove me`) and `theirs` replaces it (`keep me updated`). Because lines 1–3 and 5–7 match identically across all three versions, the conflict should sit strictly before `ours` line 4 (`step 5`) with an empty `ours` side, yielding `[4, 3]`, though this was not run through `git merge-file`.
- **`conflict-append-end`** (`regions: [[5, 5]]`): All files end with `\n` so line 4 (`- cherry`) is identical across all three versions and only line 5 should be inside the conflict. If `git merge-file` ever included the preceding line, the region could shift by one line to `[4, 5]` (still overlapping `[5, 5]`).
- **`conflict-two-regions-same-file`** (`regions: [[2, 4], [13, 13]]`): The two conflicting edits are separated by 8 unchanged lines (`m1`–`m8`), so `git merge-file` should emit two distinct conflict blocks, and the 2-line expansion in `ours`'s first conflict shifts the second conflict from `base` line 11 to `ours` line 13. Unverified with `git merge-file`.
- **`conflict-both-add-same-path`** (`regions: [[1, 3]]`): Both sides create `added.txt` with disjoint lines over an empty base. Expected to yield a single conflict covering all 3 lines of `ours`, unverified with `git merge-file`.
- **`clean-multi-file-multi-hunk`**: In `a.txt`, `ours` edits lines 2 and 10 and `theirs` edits lines 6 and 15, leaving 3–4 unchanged lines between any two edits across sides and 7–8 unchanged lines between hunks on the same side. Expected to merge cleanly in `git merge-file`, unverified by machine.
- **`base-changed-hunk-mismatch`**, **`base-changed-theirs-fails`**, **`base-changed-both-fail`**: Depend on `git diff --no-index` using its default 3-line unified context (`-U3`) so that the passing side's hunk does not touch the line altered in `shown_base` (separated by at least 2 buffer lines beyond the 3-line context). If the runner passes a larger `-U` context to `git diff`, the passing side would also fail.
- **`base-changed-missing-target-file`**, **`base-changed-create-existing-file`**, **`base-changed-first-failing-path`**: Rely on `git apply --check` validating the entire `<ours>` diff (including paths not touched by `<theirs>`), and in `base-changed-first-failing-path` on `git diff --no-index` emitting `a.txt`, `b.txt`, `c.txt` in lexicographical order so `b.txt` is reported first.
- **`missing-base-and-ours`**, **`missing-ours-and-theirs`**: Rely on the runner supporting a list value for `"drop"`.

---

## 3. Weaknesses of This Acceptance Suite

Even if a tool passes all 26 cases, several classes of broken or non-compliant implementations could still slip through:

1. **Coarse / fake `regions` exploit overlap grading.**
   - Under `README.md`'s overlap rule, an empty range `[n, n - 1]` overlaps any range containing `n` or `n - 1` — which means even `[1, 0]` overlaps `[1, k]` for any `k >= 1`, and `[4, 3]` overlaps `[1, 6]`.
   - Worse, a single huge region like `[1, 999999]` (or `[1, len(ours)]`) overlaps *every* expected region in a file, including both `[2, 4]` and `[13, 13]` in `conflict-two-regions-same-file`, and every reported region overlaps at least one expected region.
   - Thus a tool that never parses conflict line numbers and always reports `[[1, 1000]]` for every conflicting file would pass every `conflict` case under the contract's overlap criterion.

2. **Type-blind exit 2 checks.**
   - Because `"drop"` only deletes inputs, a tool that checks `os.path.exists()` rather than verifying directory vs. regular file (`<base>` must be a folder, `<ours>` must be a file) will pass all 5 `missing` cases.

3. **Input mutation and resource leaks.**
   - Cases only inspect exit code and stdout JSON. A tool that modifies files inside `<base>` or `<theirs>`, writes temporary files into the working directory without cleanup, or calls forbidden external programs/network could still pass unless the harness separately verifies cleanliness and sandboxing.

4. **Ignored `summary` contract.**
   - A tool that omits `"summary"`, prints an empty string, or prints invalid multi-line prose passes if the checker only inspects `compared` and `conflicts`.

5. **Untested diff and file edge cases.**
   - No binary/non-text files, no empty (`""`) files, no files missing a trailing newline, no CRLF line endings, and no spaces or non-ASCII characters in file paths.
   - No adjacent-line edits (0 unchanged lines between `ours` and `theirs` edits), which test `git merge-file`'s exact adjacency boundary.
   - No two-sided deletion, no delete-vs-modify under `theirs_as: "folder"`, no both-add-identical-content case, and no exit-3 failure caused by deleting a missing/modified file or by pure context-line mismatch (where the edited line itself still matches).
   - No empty (0-byte) diff test and no rename / mode-change diff test.

---

## 4. Cases added later (#249)

The notes above are kept as written for the first 26 cases. Fourteen cases were added afterwards
for the corners section 3 lists, by the author of the tool written by hand
(`tests/fixtures/tools/conflicts.py`), not by this evaluator. Their expected regions were worked
out by `bench/case1/holds.py` (a real `git merge-file`), the diffs are made by `git diff --no-index
--binary`, and a test holds the two to each other:

- `clean`: `clean-theirs-empty-diff`, `clean-both-remove-same-path`, `clean-folder-both-remove-same-path`,
  `clean-nul-byte-not-compared`, `clean-nul-byte-in-folder`, `clean-path-with-blank`.
- `conflict`: `conflict-no-final-newline`, `conflict-crlf`, `conflict-path-with-blank`,
  `conflict-folder-theirs-removes-ours-edits`, `conflict-folder-ours-removes-theirs-edits`.
- `missing`: `missing-base-is-a-file`, `missing-ours-is-a-folder` (the case's `wrong_kind`).
- `base_changed`: `base-changed-removes-absent-path`.

Since the notes were written the runner has also come to check items 1, 3 and 4 of section 3:
regions are compared exactly, the input folder is compared before and after, and `summary` is
required.
