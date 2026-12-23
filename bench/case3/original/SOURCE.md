# Where `debate.py` comes from

- Repository: `awei-git/tetra-architecture` (public)
- Commit: `3e1929b1c72a34ebc65893f0aba175f74e808cba`
- Path there: `llm/debate.py`
- SHA-256: `f49fc6fdcd17909c5af7e39e3aa967b65a480d18a51bca5fd41a7fdb332d746e`

The file here is that file byte for byte. Nothing in this folder is edited: columns A and B of
case 3 import it as it is and pass it one model client and one set of fixed data slices. Its one
import from outside the standard library (`signal_eval.record`, inside `signal_ledger_sink`) is
never reached, because case 3 gives it a sink of its own.

Check the copy:

    shasum -a 256 bench/case3/original/debate.py
