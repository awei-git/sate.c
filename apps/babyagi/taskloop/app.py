"""One run of BabyAGI, from its settings to the end of the list."""
from __future__ import annotations

import time

import openai

from . import prompts, settings, stores
from .model import Model
from .settings import GREEN, OFF, PINK, YELLOW


def main():
    s = settings.load()
    model = Model(s)
    settings.announce(s, model.load_llama)
    openai.api_key = s.key
    results, tasks = stores.results(s, model.embedder), stores.tasks(s)
    if not s.joins:
        tasks.append({"task_id": tasks.next_task_id(), "task_name": s.first_task})
    while not tasks.is_empty():
        print(f"{PINK}\n*****TASK LIST*****\n{OFF}")
        for name in tasks.get_task_names():
            print(" • " + str(name))
        task = tasks.popleft()
        print(f"{GREEN}\n*****NEXT TASK*****\n{OFF}")
        print(str(task["task_name"]))
        result = execute(s, model, results, str(task["task_name"]))
        print(f"{YELLOW}\n*****TASK RESULT*****\n{OFF}")
        print(result)
        results.add(task, result, f"result_{task['task_id']}")
        new = create(s, model, result, task["task_name"], tasks.get_task_names())
        print("Adding new tasks to task_storage")
        for name in new:
            added = {"task_name": name, "task_id": tasks.next_task_id()}
            print(str(added))
            tasks.append(added)
        if not s.joins:
            ranked = rank(s, model, tasks.get_task_names())
            if ranked:
                tasks.replace(ranked)
        time.sleep(5)
    print("Done.")


def execute(s, model, results, task):
    return model.ask(prompts.execute(s.objective, task, results.query(query=s.objective, top_results_num=5)))


def create(s, model, result, task, waiting):
    prompt = prompts.create(s.objective, result, task, waiting)
    print(f"\n*****TASK CREATION AGENT PROMPT****\n{prompt}\n")
    reply = model.ask(prompt)
    print(f"\n****TASK CREATION AGENT RESPONSE****\n{reply}\n")
    return [name for _, name in prompts.read(reply, numbered=True)]


def rank(s, model, waiting):
    prompt = prompts.rank(s.objective, waiting)
    print(f"\n****TASK PRIORITIZATION AGENT PROMPT****\n{prompt}\n")
    reply = model.ask(prompt)
    print(f"\n****TASK PRIORITIZATION AGENT RESPONSE****\n{reply}\n")
    if not reply:
        print("Received empty response from priotritization agent. Keeping task list unchanged.")
        return None
    return [{"task_id": number, "task_name": name} for number, name in prompts.read(reply, numbered=False)]
