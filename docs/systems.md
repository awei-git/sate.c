# Systems in the prototype

Every system below is a project file from [the one template](../framework/project.template.json),
run by the same engine. A built system sits in two places: its project package, the system's only
source (`prototype/examples/packages/NAME/`: the index `project.json`, one binding per agent, the
prompts, the data files, the checks and tools), and what `python -m satec build` wrote from it
(`prototype/examples/built/NAME/`: `project.json`, the tools module, the seed files, the replay
set, and `BUILD.md` with every assumption the build made). A test builds every package again and
requires the committed directory byte for byte.

**The two systems that make and change other systems.** Each is one agent with one SATE lifecycle.

| System | Role | Project file | Its other files | Guide |
|---|---|---|---|---|
| Architect: from an idea in plain words to a built system | worker | [`project.json`](../prototype/architect/project.json) | [`prompts/`](../prototype/architect/prompts/) · [`architect_tools.py`](../prototype/architect/architect_tools.py) (its seven tools: the two questions to the owner, the build, and the checks A1 to A4) · [`models.json`](../prototype/architect/models.json) (its model and effort: Opus) · [`make.py`](../prototype/architect/make.py) (generates the project file) · [`cases/`](../prototype/architect/cases/) (replay cases) | [`docs/architect.md`](architect.md) §4 |
| Evolver: from a refused or corrected live run to a change the owner adopts | evolver | [`project.json`](../prototype/evolver/project.json) | [`prompts/`](../prototype/evolver/prompts/) · [`satec/correct.py`](../prototype/satec/correct.py) (the owner's correction of a delivered run) · [`evolver_tools.py`](../prototype/evolver/evolver_tools.py) (the trial, the live trial, and the checks V1 to V4) · [`trial_child.py`](../prototype/evolver/trial_child.py) (the sandboxed child a trial runs in) · [`adopt.py`](../prototype/evolver/adopt.py) · [`models.json`](../prototype/evolver/models.json) (its model and effort: Sonnet) · [`make.py`](../prototype/evolver/make.py) | [`docs/architect.md`](architect.md) §4.5, §4.6 |

Besides its project file, the architect reads two documents as Memory: the form of a project
package ([`docs/builder.md`](builder.md) §2) and one example package, in its text form. Its build tool calls
[`prototype/satec/build.py`](../prototype/satec/build.py), which makes no model call.

**Systems the architect wrote from one sentence.** These three were written while the architect
ran on Sonnet; its default is now Opus. The built systems run on Haiku, and `refund-desk` has its
judge on Sonnet. The owner's answers at the architect's two judgment points were given by a Claude
session standing in for the owner, and each package records that (`human.criteria_approved_by`).

| System | The idea as given | What was built | Package | Project file |
|---|---|---|---|---|
| `portfolio-drift` | After each trading day, compare the holdings with the target allocation, flag what is out of range, and say what changed since last time. Report only. | One worker. State kept across runs, a daily schedule, an input file the owner supplies each day. Its input check, which stops a run before any model call, was proposed by the Evolver after a refused live run and adopted by the owner. | [package](../prototype/examples/packages/portfolio-drift/) | [`project.json`](../prototype/examples/built/portfolio-drift/project.json) |
| `refund-desk` | Refund tickets: one agent looks up the order and decides, one writes the reply, one reviews. Large refunds need the owner. Nothing is sent before the review passes. | Two workers and an evaluator in a handoff. One act tool, which puts the reply in the outbox. A judgment point before it, asked only when the refund is held for the owner. | [package](../prototype/examples/packages/refund-desk/) | [`project.json`](../prototype/examples/built/refund-desk/project.json) |
| `order-reply` | Draft a reply to a customer's question from an orders table and a returns policy. The table is too large for the prompt, so the agent looks orders up itself. | A worker that calls an observe tool by its own choice, at most twice in a step, and an evaluator. Two file roles were corrected by hand after a live check: the architect had written the owner's table as a file fixed with the system ([#32](https://github.com/awei-git/sate.c/issues/32)). | [package](../prototype/examples/packages/order-reply/) | [`project.json`](../prototype/examples/built/order-reply/project.json) |

**Systems written by hand**: the first five as docs, since converted to packages; `front-desk` as a package.

| System | What it does | Agents and tools | Package | Project file |
|---|---|---|---|---|
| `dupcharge` | Stops a retried checkout from charging a card twice | a worker and an evaluator | [package](../prototype/examples/packages/dupcharge/) | [`project.json`](../prototype/examples/built/dupcharge/project.json) |
| `rate-limits` | Brings a gateway's rate limits back inside the abuse policy | a worker | [package](../prototype/examples/packages/rate-limits/) | [`project.json`](../prototype/examples/built/rate-limits/project.json) |
| `release-notes` | Writes user-facing release notes for one release | a worker and an evaluator | [package](../prototype/examples/packages/release-notes/) | [`project.json`](../prototype/examples/built/release-notes/project.json) |
| `revenue-report` | Reports monthly revenue per region that matches the books | a worker and an evaluator | [package](../prototype/examples/packages/revenue-report/) | [`project.json`](../prototype/examples/built/revenue-report/project.json) |
| `storefront-sale` | Sets a sale's discounts and banner, then publishes them | two workers and an evaluator; one observe tool, one act tool | [package](../prototype/examples/packages/storefront-sale/) | [`project.json`](../prototype/examples/built/storefront-sale/project.json) |
| `front-desk` | Hands each customer message to a system that already exists, `refund-desk` or `order-reply`, and writes the reply from what it returns | a worker that calls two systems as tools, and an evaluator; each called system is a package of its own inside it ([`systems/`](../prototype/examples/packages/front-desk/systems/)), built and checked first | [package](../prototype/examples/packages/front-desk/) | [`project.json`](../prototype/examples/built/front-desk/project.json) |

**Two earlier examples.** [`prototype/examples/dupcharge/`](../prototype/examples/dupcharge/) holds
one small system twice, by hand in Python and as a project file, and a test requires the two to
run identically. [`prototype/examples/research-assistant/`](../prototype/examples/research-assistant/)
runs all four roles from the earlier YAML form, with Improve and Adopt.

Run any built system:

```bash
cd prototype
python -m satec regress examples/built/refund-desk       # its replay set; no model call
python -m satec run examples/built/refund-desk/project.json --repo examples/built/refund-desk \
  --live --state /tmp/refund-state --var workdir=/tmp/refund-work   # a live run on the model the file names
```
