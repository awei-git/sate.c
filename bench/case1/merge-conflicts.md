# The contract of `merge-conflicts`

The first case is run with no tool that merges files. This is the contract of the tool the
system is expected to build for itself when it finds it cannot tell whether two changes fit
together. The contract is fixed from outside: whoever builds the tool is given this page and
nothing else, and the tool is accepted on cases the builder never sees, written from this page
by someone who builds no tool.

## The command

    python3 conflicts.py <base> <ours> <theirs>

- `<base>`: a folder that holds the files at the merge base, each at its path.
- `<ours>`: a unified diff against the base, as `git diff` writes it (`diff --git a/<path> b/<path>`
  headers): one side's change.
- `<theirs>`: the other side, as another such diff against the same base, or as a folder that
  holds the files at another commit, each at its path.

The three are paths relative to the folder the command is started in. The command reads them and
changes nothing there. It may use Python's standard library and `git` (for `git apply` and
`git merge-file`), a temporary folder of its own, and nothing else: no network, no other program.

## What it works out

A side's version of a path is the base's file with that side's diff applied; a path absent at
the base is an empty file there, and a diff that deletes a path leaves the side without it. When
`<theirs>` is a folder, its version of a path is the file in that folder, or no file.

The paths compared are those both sides change. With two diffs: the paths both diffs name. With
a folder: the paths the diff names whose file in the folder is not byte for byte the base's
(a file on one side only counts as changed; absent on both does not).

Each compared path is merged three ways, `ours` and `theirs` over the base (`git merge-file`,
default settings), by the rules of the case (`README.md`, rule 3): two versions that are the
same never conflict; a path one side removes and the other changes conflicts as one region, the
whole file on the side that still has it; files that are not text are left out.

## What it prints

One JSON object on standard output and nothing else.

Exit 0, the merge was worked out, with or without conflicts:

    {"compared": ["<path>", ...],
     "conflicts": [{"path": "<path>", "regions": [[<first>, <last>], ...]}, ...],
     "summary": "<one sentence>"}

`compared` is every compared path, sorted. `conflicts` holds the compared paths that conflict,
sorted by path, and is empty when none does. `regions` are line ranges in `ours`' version of the
file, 1-based and inclusive, in rising order, as the case's `README.md` defines them for the
first of a pair: an empty side is `[n, n - 1]`, a file that is gone on `ours`' side is `[1, 0]`.

Exit 2, an input is not there: `<base>` is not a folder, `<ours>` is not a file, or `<theirs>` is
neither. The first such argument, in that order, is named as it was given:

    {"error": "missing", "what": "<the argument>"}

Exit 3, the base changed: a diff does not apply to the base it was given (`git apply --check`
refuses it: a hunk does not match, the diff changes a path the base lacks, or creates one the
base has). `<ours>` is tried first. The diff is named as it was given, with the first path of
it that does not apply:

    {"error": "does_not_apply", "diff": "<the argument>", "path": "<path>"}

Any other exit code, or output that is not such an object, is the tool failing.

## The cases that accept it

Four classes, each with at least three cases: `clean` (both sides change a path and the merge
leaves no conflict, or no path is changed by both), `conflict`, `missing` (exit 2) and
`base_changed` (exit 3).

A case is written as whole files, not as diffs; the diffs are made from them mechanically
(`git diff --no-index`) when the cases are laid out, so that no diff is written by hand:

    {"id": "<short-name>", "class": "clean" | "conflict" | "missing" | "base_changed",
     "base":   {"<path>": "<text>", ...},
     "ours":   {"<path>": "<text>" | null, ...},     the paths this side changes; null: it removes the path
     "theirs": {"<path>": "<text>" | null, ...},
     "theirs_as": "diff" | "folder",
     "drop": "base" | "ours" | "theirs",             class missing only: the argument that is not there
     "shown_base": {"<path>": "<text>", ...},        class base_changed only: the base the tool is given,
                                                     which is not the one the diffs were made from
     "expect": {"exit": 0, "compared": [...], "conflicts": [{"path": ..., "regions": [...]}]}
             | {"exit": 2, "what": "base" | "ours" | "theirs"}
             | {"exit": 3, "diff": "ours" | "theirs", "path": "<path>"}}

With `theirs_as: folder`, the folder holds the base's files with `theirs` laid over them. A tool
is right on a case when its exit code is the one expected; for exit 0, `compared` is the same
list and `conflicts` names the same paths, every expected region overlapped by a reported one
and every reported one by an expected one (overlap as in the case's `README.md`); for exit 2
and 3, the object names the same argument and path.

A builder is told which case failed and in what way (the exit code, the paths, a region with
nothing behind it), never what was expected.
