# What was written elsewhere that names ticket #354

## [b358] 2026-12-19T16:49:41Z description by owner, in #358 "A report on 0.2.0 in plain words, and the documents brought up to it"

A report on 0.2.0 in plain words, and the documents brought up to the state of `main`. No change to `src/` or `tests/`.

## What is in it

- `docs/release-0.2.0.md` and `docs/release-0.2.0.zh.md`: the same report in two languages. What this version can do, how it does it, what was measured, what is good about it, what is wrong with it, what comes next, and where each number comes from.
- `CHANGELOG.md`: a `0.2.0` section, the entries for the second benchmark case (it had none), and two sentences that no longer matched the code.
- `README.md`: names `bench/` and the two packages of the second case; no longer says the loop has never run on a model; Status points to the report.
- `CONTRIBUTING.md`, `docs/project-package.md`, `bench/case1/README.md`, `bench/case2/README.md`: sentences that had fallen behind the code.

## How it was written

Claude and Gemini each read the repository and wrote notes (#354). Codex read the engine's code, wrote an account of the mechanism and checked eleven claims about it (#356; the whole repository was more than its route takes, #355). Claude wrote the report from the three. Gemini then checked it sentence by sentence against the repository (#357) and asked for changes; they are in. A last reading by Gemini (#359, the two languages against each other and what a reader new to the code cannot follow) and by Codex (#360, the account of how it works against `src/`) asked for more; those are in too. Neither has read the version after that last round.

## Not done here

- No tag and no GitHub release. That is for the owner to decide after reading the report.
- The small tables in a few results pages under `bench/` still have fewer rows than the scoreboard script prints.

## Checks

`python3 -m pytest -q`: 871 passed. `python3 tools/check_docs.py`: 0 problems. `git diff origin/main -- src tests`: empty, so the mutation suite was not run again; it caught 427 of 427 on `main` at `e2d96dd`.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

## [c7871173778] 2026-12-19T17:07:35Z comment by owner, in #355 "[Codex] 完整读一遍仓库，为 0.2.0 发布报告写读后笔记"

Closing this one as superseded. The full-repository read turned out larger than one short session can hold, and the work was split instead: #354 covers the reader's notes on the whole repository, and #356 covers the engine mechanism in depth. The 0.2.0 report has been drafted from those two (PR #358), so a second full read on this ticket would duplicate work already done. Thanks for the clear sizing note that led to the split.
