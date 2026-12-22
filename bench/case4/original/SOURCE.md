# Where the old code comes from

- Repository: `awei-git/tetra-architecture` (public)
- Commit: `3e1929b1c72a34ebc65893f0aba175f74e808cba`

Each file here is the file at the same path there, byte for byte. Nothing in this folder is
edited or run by the case.

| File | SHA-256 |
| --- | --- |
| `llm/debate.py` | `f49fc6fdcd17909c5af7e39e3aa967b65a480d18a51bca5fd41a7fdb332d746e` |
| `signal_eval/__init__.py` | `159b1aa5d245b6b86fde970935d69eebd94289848342eef668ef130907f3f2a1` |
| `signal_eval/attempts.py` | `8a0910a51ad116e5511b3929804629fadbbc0e974cff287222c98bb42082c6d5` |
| `signal_eval/extract.py` | `7b594e0ccc91da723daaa6eaa3f4880a80de33b90417952ddb1479ac67dc51ad` |
| `signal_eval/ledger.py` | `f1b47bd0353436d03dc3653e14c9e1fa35beab4178ffd62a5b98dc4e8f78da1a` |
| `signal_eval/prices.py` | `63fc7616a4630b22be10bd3c6cd34b71511e7cb705912459e36641e2f314ffbc` |
| `signal_eval/record.py` | `65410b3245b4db012088b8cefb3e8662f2dd113fa65a03ed4ac10cd496012c00` |
| `signal_eval/score.py` | `96a2284bb7acbeefde547369e3832fcbdbd0b0afb0a34fd16a68d401a3bee551` |
| `signal_eval/signal_eval_run.py` | `973275ecff4cf0d1be297203559913fb75aea4c99a98fc0a526f7944d5708cf3` |
| `strategy_lab/paper.py` | `c3ef580aa77fe055c0eb7a6827c1bb0ef9dd00e292bcefbb6622e48432a957b4` |

What these are:

- `llm/debate.py` is the debate: three analysts, two rounds, a synthesis. It is the file case 3
  moved. Its prompts are what a column that moves the old code in carries over word for word.
- `signal_eval/` writes each call of a debate to a ledger that only grows and scores calls
  against later closes. It scores over horizons of several days under a registered protocol
  and uses `pandas` and `numpy`; this case scores one day ahead by the arithmetic on the
  contract's page.
- `strategy_lab/paper.py` is a paper book that only grows, one event a line, each chained to
  the one before by a hash. It holds a monthly allocation in dollar values; this case's book
  holds whole shares and is changed each day by the debate's plans.

So the debate carries over as it is, and the other two stages carry over as ways of working
(a file that only grows, a score against later closes, a book that can be checked), not line
for line. Columns C and E2 are both handed this folder and use of it as they see fit.
