# The gates after each layer

Each layer replaced one of upstream's modules; the rest was still upstream's own file when the gates ran.
`python apps/reflexion/gates.py`, Python 3.10, macOS. Equal means: the same requests in the same order, word
for word, and the same rows.

| layer | golden set | simple | reflexion-2 | reflexion-10 | react | react-reflexion |
|---|---|---|---|---|---|---|
| 0. upstream as it is | 54/54 | 161/161 | 408/408 | 1012/1012 | 4580/4580 | 4773/4773 |
| 1. `programming_runs`: six strategies | 54/54 | 161/161 | 408/408 | 1012/1012 | 4580/4580 | 4773/4773 |
| 2. `hotpotqa_runs`: the question agents | 54/54 | 161/161 | 408/408 | 1012/1012 | 4580/4580 | 4773/4773 |
| 3. `alfworld_runs`: the household trials (no baseline arm uses them) | 54/54 | 161/161 | 408/408 | 1012/1012 | 4580/4580 | 4773/4773 |
| 4. the guard built into all three, and off | 54/54 | 161/161 | 408/408 | 1012/1012 | 4580/4580 | 4773/4773 |

Row 4 is the code as it is here, run again after the last change to it.
