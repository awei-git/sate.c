# SATE.C on LangGraph

The same project file, run by [LangGraph](https://github.com/langchain-ai/langgraph) instead of
the engine's own loop.

LangGraph answers one question: which step runs next. SATE.C answers the others: what a step may
read and write, which tools it may call, what the run may spend, who is asked before an act, what
evidence the run leaves, and what may be changed afterwards. This adapter keeps the two apart.

```bash
# from the repository root
pip install -e prototype langgraph
export PYTHONPATH=prototype/backends/langgraph

# a built example's recorded cases, no model call: a refund desk, then a desk that calls two systems
python -m satec_langgraph regress prototype/examples/built/refund-desk
python -m satec_langgraph regress prototype/examples/built/front-desk

# the graph LangGraph draws from the project file, as Mermaid text; nothing runs
python -m satec_langgraph graph prototype/examples/built/refund-desk/project.json

# a live run of a built system
python -m satec_langgraph run BUILT/project.json --repo BUILT --live --state STATE --var workdir=WORK
```

Set `SATEC_LANGGRAPH_TRACE=FILE` to get one line for each graph LangGraph ran: which flow or which
agent's loop, how many nodes, how many checkpoints.

`python -m satec_langgraph` takes every command `python -m satec` takes.

## What LangGraph does here

| In the project file | In LangGraph |
|---|---|
| each step of `flow` | one node |
| the step that follows | an edge |
| `branch`, `repeat` | a conditional edge to the step named in `to` |
| an agent's Act, then Eval, and `revise` back to Act | two nodes and the edge back |
| a called system | its own graph, compiled from its own project file |

After every node LangGraph keeps a checkpoint.

## What stays with SATE.C

Everything a node does. The body of each node is the engine's own code for that step, so the
interface and its whitelist, write scopes, the budget lines and the cap across called systems,
judgment points, the trial that carries out no gated act, the evidence and the run record are the
same code on both executors. The adapter is one file, `satec_langgraph.py`, and replaces three
functions: `Flow.go`, `Flow.plan` and `Agent.task_loop`.

## Checked

- The prototype's test suite passes with LangGraph walking the steps, and CI runs it that way on
  every push: `cd prototype && SATEC_EXECUTOR=langgraph python -m pytest -q`.
- Every built example's regression set gives the same row for every case on both executors
  (`tests/test_langgraph_backend.py`, skipped where LangGraph is not installed).
- The cost of the extra layer is about 1 ms a step.

## Limits

- **A dead process cannot be resumed from the checkpoint.** The checkpoint holds the position in
  the flow. The run's working values are held by the engine, in memory. To resume from LangGraph's
  checkpoint they have to be part of the graph's state.
- **A run that waits for a person still holds its process.** A judgment point writes its question
  and waits for the answer file inside the node. LangGraph's `interrupt` would let the process end
  and a later one continue; for that the node has to be safe to run twice, because LangGraph runs
  a node from its start again when it resumes.
- **The guarantees come from the node bodies, not from the graph.** A node added to the graph by
  hand is ordinary Python: it can write any file and call any model without a line in the budget.
  A system keeps what SATE.C promises only while every node is one the project file declares.
- **The adapter repeats a little of the engine.** What one step does and where the flow goes
  next, and the stop rules of the Act and Eval loop, are written once in the engine and once here
  (about 120 lines). CI runs the whole suite on both executors, so a change made to one and not
  the other shows as a failing test. The cleaner form is for the engine to offer "run this one
  step" as a function both executors call.

Written against LangGraph 1.3.
