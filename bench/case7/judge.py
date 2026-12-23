"""Which answers of the SQL agent are right: the query handed in gives the same set of rows as the reference (bench/case6/sql.py).

Run by src/admit.py. BIRD_DBS names the folder of the databases. The package that is tried is shown neither this nor the questions' marks.
"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from bench.case6 import sql  # noqa: E402

judge = sql.judge_on(Path(os.environ["BIRD_DBS"]))
print(json.dumps([(wrong := judge(a["item"], a["artifact"])) and wrong["group"] for a in json.load(sys.stdin)]))
