"""One run of BabyAGI, from its settings to the end of the list."""
from __future__ import annotations

import openai

from . import guard, settings, stores
from .engine import Exchange
from .model import Model


def main():
    asked, s = guard.load(), settings.load()
    model = Model(s)
    settings.announce(s, model.load_llama)
    openai.api_key = s.key
    results, tasks = stores.results(s, model.embedder), stores.tasks(s)
    if not s.joins:
        tasks.append({"task_id": tasks.next_task_id(), "task_name": s.first_task})
    Exchange(s, model, results, tasks, asked).go()
