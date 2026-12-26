# Stage 2: converting older frameworks into SATE.C

Stage 2 is the framework's first external test. Older agent frameworks are converted into
SATE.C form, module by module, behind equivalence gates. Three questions are asked of the result:

1. Does the SATE.C architecture make sense? The conversion itself is the test; findings go to
   [`architecture-check.md`](architecture-check.md).
2. Does SATE.C form improve the frameworks, by adding the layers they lack (S, T, E)?
3. Can something new grow on the converted base?

| Carrier | Pin | Why |
|---|---|---|
| [openai/swarm](swarm-archaeology.md) (first) | `6af0b4c` | Small (512-line package), multi-agent handoff, so it reaches C |
| [gpt-engineer](gpt-engineer-archaeology.md) (second, `core/` only) | `a90fcd5` | Well known, a thicker upstream test baseline (75 core tests), single agent |
| [BabyAGI](babyagi-archaeology.md) (its one script) | `e8726e3` | A plan kept as data that the model itself changes. **No upstream tests**, so L1 is none |

## Phases and gates

| Phase | Content | Gate | Status |
|---|---|---|---|
| A · Archaeology | Pin upstream; measure; run upstream tests unchanged; behaviour contract; golden set; layer gap diagnosis | None | **Done** for all three |
| B · Conversion + improvement | Module by module. L1: upstream tests unchanged, all green. L2: golden set replays equal. L3: after each module, rerun L1 + L2. Then inject the failure seeds and measure what the new layers stop, with L1/L2 not regressing | Stage 1 parent shape frozen ([#32](https://github.com/awei-git/sate.c/issues/32)) | **BabyAGI: done, on L2 alone**, see [`apps/babyagi`](../../apps/babyagi/README.md) and [the results](architecture-check.md#phase-b-babyagi-2026-12-26). The others: not started. swarm also waits for A-1 to A-4 of the [check record](architecture-check.md): it hands work on and does not get it back, which the parent shape does not cover |
| C · Something new | A proposal at the end of B | Owner's approval | Not started |

## Where things are

| What | Where |
|---|---|
| The archaeology reports and the check record | this folder |
| The golden sets: cases, expected files, manifests | [`tests/golden/swarm`](../../tests/golden/swarm/), [`tests/golden/gpt-engineer`](../../tests/golden/gpt-engineer/), [`tests/golden/babyagi`](../../tests/golden/babyagi/) |
| BabyAGI, converted: the code, its gate, the failure variants and their results | [`apps/babyagi`](../../apps/babyagi/README.md) |
| The seal on them, in every run of the tests | [`tests/test_golden_sealed.py`](../../tests/test_golden_sealed.py), [`tests/test_golden_babyagi.py`](../../tests/test_golden_babyagi.py) |

[`projects/airline-desk`](../../projects/airline-desk/) and
[`projects/code-writer`](../../projects/code-writer/) were rewritten from the same two commits, and
are something else: new packages after an example of swarm and after gpt-engineer, which never went
through these gates. They say nothing about equivalence.

## Running the gates on upstream

```bash
# swarm: L1 and L2
git clone https://github.com/openai/swarm && cd swarm && git checkout 6af0b4c
pip install -e . pytest && python -m pytest -q          # L1: 6 passed
python <sate.c>/tests/golden/swarm/golden.py check       # L2: 27/27 cases equal

# gpt-engineer: L1 (core cut) and L2
git clone https://github.com/AntonOsika/gpt-engineer && cd gpt-engineer && git checkout a90fcd5
poetry install   # Python 3.10-3.12
python -m pytest -q tests/core --deselect tests/core/test_file_selector_enhancements.py   # L1: 75 passed
python <sate.c>/tests/golden/gpt-engineer/golden.py check                               # L2: 20/20 cases equal

# BabyAGI: L2 only, there is no L1
git clone https://github.com/yoheinakajima/babyagi_archive && cd babyagi_archive && git checkout e8726e3
pip install -r requirements.txt   # Python 3.11
python <sate.c>/tests/golden/babyagi/golden.py check                                    # L2: 41/41 cases equal
```

The gate on the converted BabyAGI is `python apps/babyagi/gates.py`, with the same packages and no checkout.

A conversion is pointed at the same cases with `SWARM_IMPL=<module>`, `GPTE_IMPL=<package>` or `BABYAGI_IMPL=<script>`.
`check` also fails if any expected file no longer matches its sealed manifest.

The replays are not in this repository's CI yet: they need the upstream checkouts. Wiring them
in is part of Phase B. What CI does hold is the seal: every expected file must match its manifest.
