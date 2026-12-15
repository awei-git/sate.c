# Stage 2: converting two older frameworks into SATE.C

Stage 2 is the framework's first external test. Two older agent frameworks are converted into
SATE.C form, module by module, behind equivalence gates. Three questions are asked of the result:

1. Does the SATE.C architecture make sense? The conversion itself is the test; findings go to
   [`ARCHITECTURE-CHECK.md`](ARCHITECTURE-CHECK.md).
2. Does SATE.C form improve the frameworks, by adding the layers they lack (S, T, E)?
3. Can something new grow on the converted base?

| Carrier | Pin | Why |
|---|---|---|
| [openai/swarm](swarm/ARCHAEOLOGY.md) (first) | `6af0b4c` | Small (512-line package), multi-agent handoff, so it reaches C |
| [gpt-engineer](gpt-engineer/ARCHAEOLOGY.md) (second, `core/` only) | `a90fcd5` | Well known, a thicker upstream test baseline (75 core tests), single agent |

## Phases and gates

| Phase | Content | Gate | Status |
|---|---|---|---|
| A · Archaeology | Pin upstream; measure; run upstream tests unchanged; behaviour contract; golden set; layer gap diagnosis | None | **Done** for both carriers |
| B · Conversion + improvement | Module by module. L1: upstream tests unchanged, all green. L2: golden set replays equal. L3: after each module, rerun L1 + L2. Then inject the failure seeds and measure what the new layers stop, with L1/L2 not regressing | Stage 1 parent shape frozen ([#32](https://github.com/awei-git/sate.c/issues/32)) | Not started: stage 1 is still being restructured |
| C · Something new | A proposal at the end of B | Owner's approval | Not started |

## Running the gates on upstream

```bash
# swarm: L1 and L2
git clone https://github.com/openai/swarm && cd swarm && git checkout 6af0b4c
pip install -e . pytest && python -m pytest -q          # L1: 6 passed
python <sate.c>/stage2/swarm/golden/golden.py check      # L2: 27/27 cases equal

# gpt-engineer: L1 (core cut) and L2
git clone https://github.com/AntonOsika/gpt-engineer && cd gpt-engineer && git checkout a90fcd5
poetry install   # Python 3.10-3.12
python -m pytest -q tests/core --deselect tests/core/test_file_selector_enhancements.py   # L1: 75 passed
python <sate.c>/stage2/gpt-engineer/golden/golden.py check                              # L2: 20/20 cases equal
```

A conversion is pointed at the same cases with `SWARM_IMPL=<module>` or `GPTE_IMPL=<package>`.
`check` also fails if any expected file no longer matches its sealed manifest.

These gates are not in this repository's CI yet: they need the upstream checkouts. Wiring them
in is part of Phase B.
