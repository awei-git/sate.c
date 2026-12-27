"""What one turn of the loop does: a task is carried out, tasks are made from its result, and the
list is put in order. X is the run it is part of (engine.py)."""
from __future__ import annotations

import time

from . import guard, prompts
from .settings import GREEN, OFF, PINK, YELLOW


def loop(x):
    steps = {"execute": carry_out, "create": add_tasks, "rank": put_in_order}
    while x.state["doing"] or not x.tasks.is_empty():
        if x.state["doing"]:                         # an earlier start left it
            print(f"{GREEN}\n*****GOING ON WITH*****\n{OFF}")
            print(str(x.state["doing"]["task"]["task_name"]))
        else:
            take_next(x)
        while x.state["doing"]:
            steps[x.state["doing"]["step"]](x, x.state["doing"]["task"])
        time.sleep(5)
    if not x.state["aside"]:
        print("Done.")


def take_next(x):
    print(f"{PINK}\n*****TASK LIST*****\n{OFF}")
    for name in x.tasks.get_task_names():
        print(" • " + str(name))
    task = x.tasks.popleft()
    print(f"{GREEN}\n*****NEXT TASK*****\n{OFF}")
    print(str(task["task_name"]))
    x.save(doing={"task": task, "step": "execute"})


# -- the steps of a turn. Each one ends by writing down which comes next

def carry_out(x, task: dict):
    result = x.send("execute", task=str(task["task_name"]))
    if result is None:
        print("   *** No usable result. The task is set aside. ***")
        x.save(doing=None, aside=x.state["aside"] + [task])
        return
    print(f"{YELLOW}\n*****TASK RESULT*****\n{OFF}")
    print(result)
    if x.asked.own_results:                          # the same id if this start ends before the next line, and another takes over
        x.results.add(task, result, f"result_{x.state['run']}_{x.state['done'] + 1}", run=x.state["run"], objective=x.settings.objective)
    else:
        x.results.add(task, result, f"result_{task['task_id']}")
    x.save(doing={"task": task, "step": "create", "result": result}, done=x.state["done"] + 1)


def add_tasks(x, task: dict):
    names = x.send("create", task=task["task_name"], result=x.state["doing"]["result"], waiting=x.tasks.get_task_names())
    if names is None:
        print("   *** No list that can be read. No task is added. ***")
    print("Adding new tasks to task_storage")
    for name in names or []:
        added = {"task_name": name, "task_id": x.tasks.next_task_id()}
        print(str(added))
        x.tasks.append(added)
    x.save(doing={"task": task, "step": "rank"})


def put_in_order(x, task: dict):
    names, ranked = x.tasks.get_task_names(), None
    if not x.settings.joins and not (x.asked.check and len(names) < 2):       # there is nothing to put in order
        ranked = x.send("rank", waiting=names)
        if ranked is None and x.asked.check:
            print("   *** The ranking was not used. The list stays as it is. ***")
        elif ranked and x.asked.check:
            ranked = guard.in_order(x.tasks.dump()["waiting"], ranked)
    if ranked:
        x.tasks.replace(ranked)
    x.save(doing=None)


# -- the three requests

def execute(x, task: str) -> str:
    objective, own = x.settings.objective, {"run": x.state["run"]} if x.asked.own_results else {}
    return x.ask(prompts.execute(objective, task, x.results.query(query=objective, top_results_num=5, **own)))


def create(x, task: str, result: str, waiting: list) -> list | None:
    def prompt(text):
        return prompts.create(x.settings.objective, text, task, waiting)
    reply = _printed(x, "\n*****TASK CREATION AGENT", prompt(x.model.fitted(prompt, result) if x.asked.check else result))
    return guard.new_tasks(reply) if x.asked.check else [name for _, name in prompts.read(reply, numbered=True)]


def rank(x, waiting: list) -> list | None:
    reply = _printed(x, "\n****TASK PRIORITIZATION AGENT", prompts.rank(x.settings.objective, waiting))
    if x.asked.check:
        return guard.listed(reply)
    if not reply:
        print("Received empty response from priotritization agent. Keeping task list unchanged.")
        return None
    return [{"task_id": number, "task_name": name} for number, name in prompts.read(reply, numbered=False)]


def _printed(x, title: str, prompt: str) -> str:
    print(f"{title} PROMPT****\n{prompt}\n")
    reply = x.ask(prompt)
    print(f"{title.replace('*****', '****')} RESPONSE****\n{reply}\n")
    return reply
