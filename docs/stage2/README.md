# Stage 2: converting two older frameworks into SATE.C

Stage 2 is the framework's first external test. Two older agent frameworks are converted into
SATE.C form, module by module, behind equivalence gates. Three questions are asked of the result:

1. Does the SATE.C architecture make sense? The conversion itself is the test; findings go to
   [`architecture-check.md`](architecture-check.md).
2. Does SATE.C form improve the frameworks, by adding the layers they lack (S, T, E)?
3. Can something new grow on the converted base?

| Carrier | Pin | Why |
|---|---|---|
| [openai/swarm](swarm-archaeology.md) (first) | `6af0b4c` | Small (512-line package), multi-agent handoff, so it reaches C |
| [gpt-engineer](gpt-engineer-archaeology.md) (second, `core/` only) | `a90fcd5` | Well known, a thicker upstream test baseline (75 core tests), single agent |
| [ChatDev 1.0](chatdev-archaeology.md) (Phase A only so far) | `31fd994` | Seven roles in a fixed chain of two-role conversations. It has no tests of its own, so there is no L1: the baseline rests on the golden set |
| [Reflexion](reflexion-archaeology.md) (programming, questions, household tasks) | `218cf0e` | A loop that judges itself and tries again, which is the shape of T. **No upstream tests that can run**: a recorded baseline of 10,934 requests stands in for L1 |

## Phases and gates

| Phase | Content | Gate | Status |
|---|---|---|---|
| A · Archaeology | Pin upstream; measure; run upstream tests unchanged; behaviour contract; golden set; layer gap diagnosis | None | **Done** for the four carriers above |
| B · Conversion + improvement | Module by module. L1: upstream tests unchanged, all green. L2: golden set replays equal. L3: after each module, rerun L1 + L2. Then inject the failure seeds and measure what the new layers stop, with L1/L2 not regressing | Stage 1 parent shape frozen ([#32](https://github.com/awei-git/sate.c/issues/32)) | Not started. swarm also waits for A-1 to A-4 of the [check record](architecture-check.md): it hands work on and does not get it back, which the parent shape does not cover. **Reflexion: done**, see [`apps/reflexion`](../../apps/reflexion/README.md) and [the results](architecture-check.md#phase-b-reflexion-2026-12-26) |
| C · Something new | A proposal at the end of B | Owner's approval | Not started |

## Where things are

| What | Where |
|---|---|
| The archaeology reports and the check record | this folder |
| The golden sets: cases, expected files, manifests | [`tests/golden/swarm`](../../tests/golden/swarm/), [`tests/golden/gpt-engineer`](../../tests/golden/gpt-engineer/), [`tests/golden/chatdev`](../../tests/golden/chatdev/) |
| Generative Agents, a later carrier, Phase A only | [its report](generative-agents-archaeology.md), [`tests/golden/generative-agents`](../../tests/golden/generative-agents/) |
| Reflexion, converted: the code, its gates, the failure variants and their results | [`apps/reflexion`](../../apps/reflexion/README.md) |
| Its golden set and its recorded baseline | [`tests/golden/reflexion`](../../tests/golden/reflexion/) |
| The seal on them, in every run of the tests | [`tests/test_golden_sealed.py`](../../tests/test_golden_sealed.py) |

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

# ChatDev 1.0: L2 only
git clone -b chatdev1.0 https://github.com/OpenBMB/ChatDev && cd ChatDev && git checkout 31fd994
python3.9 -m venv ../venv && ../venv/bin/pip install -r requirements.txt httpx==0.27.2
CHATDEV_PYTHON=$PWD/../venv/bin/python python3 <sate.c>/tests/golden/chatdev/golden.py check   # 34/34 cases equal
```

A conversion is pointed at the same cases with `SWARM_IMPL=<module>`, `GPTE_IMPL=<package>` or `CHATDEV_ROOT=<folder>`.
`check` also fails if any expected file no longer matches its sealed manifest.

The replays are not in this repository's CI yet: they need the upstream checkouts. Wiring them
in is part of Phase B. What CI does hold is the seal: every expected file must match its manifest.
