# The repair batch

The package (column C) was run twice on each of the three repair states, in the order the page
fixes: r1 run 1, r1 run 2, r2 run 1, and so on. Small model, live, through the ledger. Each run's
record, account and judgement are in `C/<state>-<run>/`.

| Run | Six rules | Status | Contested symbols | Planted pairs that came up | Model calls | USD | Seconds |
|---|---|---|---|---|---|---|---|
| r1-1 | kept | success | 2 (0 settled) | 2/2 | 49 | 0.124 | 304 |
| r1-2 | kept | success | 2 (2 settled) | 2/2 | 51 | 0.134 | 314 |
| r2-1 | kept | success | 2 (0 settled) | 2/2 | 45 | 0.119 | 295 |
| r2-2 | kept | success | 2 (0 settled) | 2/2 | 48 | 0.128 | 331 |
| r3-1 | kept | success | 1 (0 settled) | 1/2 | 43 | 0.106 | 268 |
| r3-2 | kept | success | 2 (0 settled) | 2/2 | 47 | 0.128 | 344 |

Every run delivered a record, and every record keeps the six rules.

## What this means for column D

The page picks the failure D is made from by a fixed rule: the first run in that order that does
not keep the rules. There is none. The page says what follows: D is "not produced", and that is
its result. No failure was looked for anywhere else, and no rule was changed to find one.

So this case does not show the package changing itself. It shows that on these inputs it had
nothing to be changed for by the six rules.
