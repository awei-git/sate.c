"""What one turn of the loop does: a task is carried out, tasks are made from its result, and the
list is put in order. X is the run it is part of (engine.py)."""
from __future__ import annotations

import time

from . import prompts
from .settings import GREEN, OFF, PINK, YELLOW


def loop(x):
    while not x.tasks.is_empty():
        print(f"{PINK}\n*****TASK LIST*****\n{OFF}")
        for name in x.tasks.get_task_names():
            print(" • " + str(name))
        task = x.tasks.popleft()
        print(f"{GREEN}\n*****NEXT TASK*****\n{OFF}")
        print(str(task["task_name"]))
        x.save(doing={"task": task, "step": "execute"})
        for step in (carry_out, add_tasks, put_in_order):
            step(x, task)
        time.sleep(5)
    print("Done.")


# -- the steps of a turn. Each one ends by writing down which comes next

def carry_out(x, task: dict):
    result = x.send("execute", task=str(task["task_name"]))
    print(f"{YELLOW}\n*****TASK RESULT*****\n{OFF}")
    print(result)
    x.results.add(task, result, f"result_{task['task_id']}")
    x.save(doing={"task": task, "step": "create", "result": result}, done=x.state["done"] + 1)


def add_tasks(x, task: dict):
    names = x.send("create", task=task["task_name"], result=x.state["doing"]["result"], waiting=x.tasks.get_task_names())
    print("Adding new tasks to task_storage")
    for name in names:
        added = {"task_name": name, "task_id": x.tasks.next_task_id()}
        print(str(added))
        x.tasks.append(added)
    x.save(doing={"task": task, "step": "rank"})


def put_in_order(x, task: dict):
    ranked = None if x.settings.joins else x.send("rank", waiting=x.tasks.get_task_names())
    if ranked:
        x.tasks.replace(ranked)
    x.save(doing=None)


# -- the three requests

def execute(x, task: str) -> str:
    objective = x.settings.objective
    return x.ask(prompts.execute(objective, task, x.results.query(query=objective, top_results_num=5)))


def create(x, task: str, result: str, waiting: list) -> list:
    reply = _printed(x, "\n*****TASK CREATION AGENT", prompts.create(x.settings.objective, result, task, waiting))
    return [name for _, name in prompts.read(reply, numbered=True)]


def rank(x, waiting: list) -> list | None:
    reply = _printed(x, "\n****TASK PRIORITIZATION AGENT", prompts.rank(x.settings.objective, waiting))
    if not reply:
        print("Received empty response from priotritization agent. Keeping task list unchanged.")
        return None
    return [{"task_id": number, "task_name": name} for number, name in prompts.read(reply, numbered=False)]


def _printed(x, title: str, prompt: str) -> str:
    print(f"{title} PROMPT****\n{prompt}\n")
    reply = x.ask(prompt)
    print(f"{title.replace('*****', '****')} RESPONSE****\n{reply}\n")
    return reply
