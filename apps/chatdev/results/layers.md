# The gate after each layer

Each layer replaced one more of upstream's modules; the rest was still upstream's own file when the gate ran. Equal means: the
same requests in the same order, word for word, the same files in the program's folder, the same log and the same end. Python 3.11, macOS.
**There is no L1 column to fill: upstream has no tests.**

| After | L1, upstream's tests | L2, golden set |
|---|---|---|
| 0. upstream as it is | none | 34/34 |
| 1. the log, and the store of files (S) | none | 34/34 |
| 2. access to the model (R) | none | 34/34 |
| 3. the tools: the test of the program, packages, pictures, the person (U) | none | 34/34 |
| 4. the talk between two roles | none | 34/34 |
| 5. the phases and the chain; nothing of upstream's code is left | none | 34/34 |
| 6. SATE.C's engine under it: each role, each tool and the company is a part (A, C, H, M) | none | 34/34 |
| 7. the guard built in, and off | none | 34/34 |

Row 7 is the code as it is here, run again after the last change to it and to the engine: `python apps/chatdev/gates.py`.
The mixed forms of rows 1 to 5 were not kept, so those rows cannot be run again from here.

- After layers 1 to 4 the module just replaced was broken on purpose, to see that the gate looked at the new one: both cases tried went red each time.
- After layer 6 the whole logs of the 34 cases, 44,627 lines, were compared with upstream's. They are the same but for times, ports, temporary folders,
  the order of rows in one table, a row of a memory that is never used, and the notice that the log's web page did not start.
