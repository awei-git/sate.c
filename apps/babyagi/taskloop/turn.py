"""What one turn of the loop does: a task is carried out, tasks are made from its result, and the
list is put in order. X is the run it is part of (engine.py)."""
from __future__ import annotations

import time

from . import prompts
from .settings import GREEN, OFF, PINK, YELLOW


def loop(x):
    tasks, joins = x.tasks, x.settings.joins
    while not tasks.is_empty():
        print(f"{PINK}\n*****TASK LIST*****\n{OFF}")
        for name in tasks.get_task_names():
            print(" • " + str(name))
        task = tasks.popleft()
        print(f"{GREEN}\n*****NEXT TASK*****\n{OFF}")
        print(str(task["task_name"]))
        result = x.send("execute", task=str(task["task_name"]))
        print(f"{YELLOW}\n*****TASK RESULT*****\n{OFF}")
        print(result)
        x.results.add(task, result, f"result_{task['task_id']}")
        new = x.send("create", task=task["task_name"], result=result, waiting=tasks.get_task_names())
        print("Adding new tasks to task_storage")
        for name in new:
            added = {"task_name": name, "task_id": tasks.next_task_id()}
            print(str(added))
            tasks.append(added)
        if not joins:
            ranked = x.send("rank", waiting=tasks.get_task_names())
            if ranked:
                tasks.replace(ranked)
        time.sleep(5)
    print("Done.")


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
