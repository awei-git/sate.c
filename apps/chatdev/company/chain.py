"""A run: the company is set up, its phases are done in the order of the config, and what is left is put away."""
from __future__ import annotations

import json
import logging
import os
import shutil
import time
from dataclasses import dataclass
from datetime import datetime

from .log import now, say, summary
from .model import SETTINGS
from .phases import LOOPS, SHOWS, Phases
from .store import Project
from .talk import Talks

OFF = {"incremental_develop": "building on an existing program", "git_management": "keeping the program in git",
       "web_spider": "looking the task up on the web", "self_improve": "rewriting the task first",
       "with_memory": "the memory of earlier programs"}


class NotConverted(Exception):
    """A part of upstream that this conversion does not have."""


@dataclass
class Settings:
    clear_structure: bool
    gui_design: bool
    background_prompt: str

    def __str__(self):
        return "".join(f"ChatEnvConfig.{name}: {value}\n" for name, value in (
            ("with_memory", False), ("clear_structure", self.clear_structure), ("git_management", False),
            ("gui_design", self.gui_design), ("incremental_develop", False), ("background_prompt", self.background_prompt)))


class Company:
    def __init__(self, configs: tuple, task: str, name: str, org: str, model, house: str, watch):
        self.configs, self.task, self.name, self.org, self.model, self.house = configs, task, name, org, model, house
        self.watch = watch                           # the guard; it does nothing unless a file asks for it (guard.py)
        self.chain, self.phases, self.roles = (_read(path) for path in configs)
        for key, what in OFF.items():
            if _true(self.chain[key]):
                raise NotConverted(f"{key}: {what} is not converted")
        for item in self.chain["chain"]:
            loop = item["phaseType"] == "ComposedPhase"
            if loop and item["phase"] not in LOOPS:
                raise NotConverted(f"{item['phase']}: this loop is not converted")
            for phase in item["Composition"] if loop else [item]:
                if phase["phase"] not in SHOWS:
                    raise NotConverted(f"{phase['phase']}: this phase is not converted")
        self.settings = Settings(_true(self.chain["clear_structure"]), _true(self.chain["gui_design"]), self.chain["background_prompt"])
        self.started = now()
        self.folder = os.path.join(house, "_".join([name, org, self.started]))
        self.log = self.folder + ".log"

    def work(self, ask, use) -> str:
        """The whole run. ASK puts a message to a role, USE calls a tool: both are the engine's."""
        self.project = Project(self.task, self.folder, self.settings, self.watch.guard.check)
        self._open()
        self.project.roster += self.chain["recruitments"]
        talks = Talks(self.project, self.roles, self.settings.background_prompt, self.model, ask, self.watch)
        phases = Phases(self.project, talks, self.phases, self.model, self.log, use, self.watch)
        alone = {}                                   # a phase outside a loop keeps what it was filled with for its next time
        for item in self.chain["chain"]:
            if item["phaseType"] == "ComposedPhase":
                phases.loop(item["phase"], item["cycleNum"], item["Composition"])
            else:
                phases.run(item["phase"], alone.setdefault(item["phase"], {}), item["max_turn_step"], _true(item["need_reflect"]), "\n\n")
        self._close()
        return self.folder

    def _open(self) -> None:
        if self.settings.clear_structure and not self.watch.guard.hold:
            for name in os.listdir(self.house):      # any file: upstream takes the whole folder for its own
                path = os.path.join(self.house, name)
                if os.path.isfile(path) and not name.endswith((".py", ".log")):
                    os.remove(path)
                    print(f"{path} Removed.")
        self.project.open()
        for path in self.configs:
            shutil.copy(path, self.folder)
        with open(os.path.join(self.folder, self.name + ".prompt"), "w") as file:
            file.write(self.task)
        rows = {"config_path": self.configs[0], "config_phase_path": self.configs[1], "config_role_path": self.configs[2],
                "task_prompt": self.task, "project_name": self.name, "Log File": self.log}
        asked = ", ".join(f"{name}={value!r}" for name, value in SETTINGS.items())
        say(f"**[Preprocessing]**\n\n**ChatDev Starts** ({self.started})\n\n**Timestamp**: {self.started}\n\n"
            + "".join(f"**{name}**: {value}\n\n" for name, value in rows.items())
            + f"**ChatDevConfig**:\n{self.settings}\n\n**ChatGPTConfig**:\nChatGPTConfig({asked})\n\n")

    def _close(self) -> None:
        self.project.write_meta()
        ended = now()
        took = (datetime.strptime(ended, "%Y%m%d%H%M%S") - datetime.strptime(self.started, "%Y%m%d%H%M%S")).total_seconds()
        info = (f"**[Post Info]**\n\nSoftware Info: {summary(self.folder, self.log, self.model)}\n\n🕑**duration**={took:.2f}s\n\n"
                f"ChatDev Starts ({self.started})\n\nChatDev Ends ({ended})\n\n")
        if self.settings.clear_structure:
            for name in os.listdir(self.folder):
                path = os.path.join(self.folder, name)
                if os.path.isdir(path) and path.endswith("__pycache__"):
                    shutil.rmtree(path, ignore_errors=True)
                    info += f"{path} Removed.\n\n"
        say(info)
        logging.shutdown()
        time.sleep(1)
        shutil.move(self.log, os.path.join(self.folder, os.path.basename(self.log)))


def _read(path: str) -> dict:
    with open(path, encoding="utf8") as file:
        return json.load(file)


def _true(text: str) -> bool:
    return text.lower() == "true"
