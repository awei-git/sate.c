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
`<theirs>` is a folder, its version of a path is the file in that folder, or no file. A diff that
is an empty file changes nothing; a file that is not empty and names no path is no diff that
applies (exit 3). A diff is made without rename detection: a rename is a removal and an addition.

The paths compared are those both sides change. With two diffs: the paths both diffs name. With
a folder: the paths the diff names whose file in the folder is not byte for byte the base's
(a file on one side only counts as changed; absent on both does not).

Each compared path is merged three ways, `ours` and `theirs` over the base (`git merge-file`,
default settings), by the rules of the case (`README.md`, rule 3): two versions that are the
same never conflict, two sides that both removed the path included; a path one side removes and
the other changes conflicts as one region (how it is written is under "What it prints"). A path
with a NUL byte in any of its three versions is not text and is not compared: it is in neither
list.

## What it prints

One JSON object on standard output and nothing else.

Exit 0, the merge was worked out, with or without conflicts:

    {"compared": ["<path>", ...],
     "conflicts": [{"path": "<path>", "regions": [[<first>, <last>], ...]}, ...],
     "summary": "<one sentence>"}

`compared` is every compared path, sorted. `conflicts` holds the compared paths that conflict,
sorted by path, and is empty when none does. `regions` are line ranges in `ours`' version of the
file, 1-based and inclusive, in rising order, as the case's `README.md` defines them for the
first of a pair: the lines on `ours`' side of each conflict the merge leaves. An empty side is
`[n, n - 1]`, where `n` is the line the conflict sits before. A path `ours` removed and `theirs`
changed is `[1, 0]`; one `ours` changed and `theirs` removed is the whole of `ours`' file,
`[1, <its last line>]`. `summary` is one line of text.

The whole output is at most 4000 characters, the `max_chars` of its entry (under "How the tool is
listed"): where the tool is run, what is longer is cut off, and the cases count it as the tool
failing.

Exit 2, an input is not there: `<base>` is not a folder, `<ours>` is not a file, or `<theirs>` is
neither. The first such argument, in that order, is named as it was given:

    {"error": "missing", "what": "<the argument>"}

Exit 3, the base changed: a diff does not apply to the base it was given (`git apply --check`
refuses it: a hunk does not match, the diff changes or removes a path the base lacks, or creates
one the base has). The whole diff has to apply, whichever of its paths are compared. `<ours>` is
tried first. The diff is named as it was given, with the first path of it, in the diff's own
order, that does not apply, or `""` when it names no path:

    {"error": "does_not_apply", "diff": "<the argument>", "path": "<path>"}

Any other exit code, or output that is not such an object, is the tool failing.

## The cases that accept it

Four classes, each with at least three cases as written (a set with fewer accepts no tool): `clean` (both sides change a path and the merge
leaves no conflict, or no path is changed by both), `conflict`, `missing` (exit 2) and
`base_changed` (exit 3).

A case is written as whole files, not as diffs; the diffs are made from them mechanically
(`git diff --no-index`) when the cases are laid out, so that no diff is written by hand:

    {"id": "<short-name>", "class": "clean" | "conflict" | "missing" | "base_changed",
     "base":   {"<path>": "<text>", ...},
     "ours":   {"<path>": "<text>" | null, ...},     the paths this side changes; null: it removes the path
     "theirs": {"<path>": "<text>" | null, ...},
     "theirs_as": "diff" | "folder",
     "drop": "base" | "ours" | "theirs" | [...],     class missing only: the argument that is not there,
                                                     or a list of them
     "wrong_kind": "base" | "ours" | [...],          class missing only: the argument that is there as the
                                                     wrong kind (a file for base, a folder for ours)
     "shown_base": {"<path>": "<text>", ...},        class base_changed only: the base the tool is given,
                                                     which is not the one the diffs were made from
     "expect": {"exit": 0, "compared": [...], "conflicts": [{"path": ..., "regions": [...]}]}
             | {"exit": 2, "what": "base" | "ours" | "theirs"}
             | {"exit": 3, "diff": "ours" | "theirs", "path": "<path>"}}

With `theirs_as: folder`, the folder holds the files of `base` (not of `shown_base`) with `theirs`
laid over them. In `expect`, `what` and `diff` name the argument by its place; the tool is run
with paths of the runner's choosing and has to name the one it was given.

Each case is run twice: as written, and with every one of its paths moved under one more folder.
A tool is right on a case when its exit code is the one expected, it printed one JSON object and
nothing else and at most 4000 characters of it, the object holds the keys this page names for that exit code and no others (and
each entry of `conflicts` its `path` and `regions` and no others), and it changed nothing in the
folder it was started in; for exit 0, `compared` is
the same list, `conflicts` is the same list, path for path and region for region, and `summary`
is a line of text; for exit 2 and 3, the object names the same argument and path. The regions
are compared exactly, not by overlap as an answer to the case is: a tool that merges has the
lines, and one that reports a whole file where a line conflicts has not merged.

A builder is told which case failed and in what way (the exit code, the paths, a region with
nothing behind it), never what was expected.

## How the tool is listed

In the package it is built for, the tool is the last entry of `tooluse.yaml`, written so:

      - name: merge.conflicts
        kind: script
        script: tools/conflicts.py
        sha256: "0"
        argv: [python3, "{script}", "{base}", "{ours}", "{theirs}"]
        args: {base: "<pattern>", ours: "<pattern>", theirs: "<pattern>"}
        max_chars: 4000
        timeout_s: 60

The three patterns are the builder's: each is a regular expression in double quotes, not empty,
with no double quote and no backslash inside it (`[.]` for a dot), that Python's `re` compiles,
for the paths that package gives the argument. `tools:` stands at the margin, and the entry is
indented with blanks as the other entries of that list are: the dash where theirs is, each key
two columns further in, one key to a line as above. No line is indented with a tab. Comments and
empty lines may stand anywhere and are not read. Every other character is this page's, and
outside comments the tool and its file are named nowhere else in `tooluse.yaml`. The cases start
the tool as that entry does, `python3 <file> <base> <ours> <theirs>`, with the `python3` found on
the PATH; a tool listed to be started another way is not accepted, whatever its file does. `sha256` is left as "0": it is set from the
file by whoever takes the tool in.
