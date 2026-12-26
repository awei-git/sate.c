"""The three requests of a turn, as upstream words them, and how upstream reads the two lists that come back."""
from __future__ import annotations

import re


def execute(objective: str, task: str, done: list) -> str:
    prompt = f"Perform one task based on the following objective: {objective}.\n"
    if done:
        prompt += "Take into account these previously completed tasks:" + "\n".join(done)
    return prompt + f"\nYour task: {task}\nResponse:"


def create(objective: str, result: str, task: str, waiting: list) -> str:
    prompt = f"""
You are to use the result from an execution agent to create new tasks with the following objective: {objective}.
The last completed task has the result: \n{result}
This result was based on this task description: {task}.\n"""

    if waiting:
        prompt += f"These are incomplete tasks: {', '.join(waiting)}\n"
    prompt += "Based on the result, return a list of tasks to be completed in order to meet the objective. "
    if waiting:
        prompt += "These new tasks must not overlap with incomplete tasks. "

    prompt += """
Return one task per line in your response. The result must be a numbered list in the format:

#. First task
#. Second task

The number of each entry must be followed by a period. If your list is empty, write "There are no tasks to add at this time."
Unless your list is empty, do not include any headers before your numbered list or follow your numbered list with any other output."""
    return prompt


def rank(objective: str, waiting: list) -> str:
    newline = "\n"
    return f"""
You are tasked with prioritizing the following tasks: {newline + newline.join(waiting)}
Consider the ultimate objective of your team: {objective}.
Tasks should be sorted from highest to lowest priority, where higher-priority tasks are those that act as pre-requisites or are more essential for meeting the objective.
Do not remove any tasks. Return the ranked tasks as a numbered list in the format:

#. First task
#. Second task

The entries must be consecutively numbered, starting with 1. The number of each entry must be followed by a period.
Do not include any headers before your ranked list or follow your list with any other output."""


def read(reply: str, numbered: bool) -> list:
    """The lines of REPLY that upstream takes for tasks, as (number, name): those with a full stop
    in them. NUMBERED: the text before it must hold a digit too."""
    found = []
    for line in reply.split("\n"):
        parts = line.strip().split(".", 1)
        if len(parts) == 2:
            number = "".join(c for c in parts[0] if c.isnumeric())
            name = re.sub(r"[^\w\s_]+", "", parts[1]).strip()
            if name and (number or not numbered):
                found.append((number, name))
    return found
