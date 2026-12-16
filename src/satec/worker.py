"""Worker: does the task. Research, write, code, use tools.

Reads one agent of a project package whose `role` is `worker`:

    {"name": "clerk", "role": "worker", "sate": {...}}

It owns the task artifact and writes it inside its own scope. It stops with a result, with
partial work, or with blockers stated as blockers.
"""
from __future__ import annotations

from sate import improve
from satec import Role

NAME = "worker"
KEYS = ()


def settle(agent, run, candidate, verdict):
    improve.writeback(agent, run, "accepted", candidate.artifact, verdict)
    return candidate.artifact


def check(spec: dict, package: dict) -> list:
    return []


def build(spec: dict) -> Role:
    return Role(NAME, "the task artifact", "a result, partial work, or blockers", settle)
