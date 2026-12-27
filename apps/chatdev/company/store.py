"""What a run holds: the task, what the roles concluded, the code and the documents, in memory and in the folder."""
from __future__ import annotations

import difflib
import os
import re
import shutil
import time

from .log import say

BLOCK = re.compile(r"(.+?)\n```.*?\n(.*?)```", re.DOTALL)


def code_in(reply: str) -> dict:
    """The files of REPLY: a line with a name in it, then a fenced block. Upstream's rules, with what they lose."""
    files = {}
    for match in BLOCK.finditer(reply):
        above, code = match.groups()
        if "CODE" in code:
            continue
        names = re.findall(r"\w+\.\w+", above)
        name = names[-1].lower() if names else ""
        if "__main__" in code:
            name = "main.py"
        if not name:
            classes = re.findall(r"class (\S+?):\n", code)
            name = (classes[-1].lower().split("(")[0] if classes else "") + ".py"
        if code:
            files[name] = "\n".join(line for line in code.split("\n") if line.strip())
    return files


class Codes:
    def __init__(self, folder: str):
        self.folder, self.version, self.files = folder, 0.0, {}

    def take(self, reply: str) -> None:
        for name, code in code_in(reply).items():
            if self.files.get(name) != code:
                old = self.files.get(name, "# None")
                diff = "\n".join(difflib.unified_diff(old.splitlines(), code.splitlines(), lineterm="", fromfile="Old", tofile="New"))
                say(f"**[Update Codes]**\n\n{name} updated.\n\n\n```\n'''\n\n'''\n{diff}\n```")
                self.files[name] = code

    def write(self) -> None:
        if os.path.exists(self.folder) and os.listdir(self.folder):
            self.version += 1.0
        os.makedirs(self.folder, exist_ok=True)
        for name, code in self.files.items():
            with open(os.path.join(self.folder, name), "w", encoding="utf-8") as file:
                file.write(code)

    def text(self) -> str:
        return "".join("{}\n```{}\n{}\n```\n\n".format(name, "python" if name.endswith(".py") else name.split(".")[-1], code)
                       for name, code in self.files.items())


class Project:
    """One program in the making. One writer: the company's own part of the engine."""

    def __init__(self, task: str, folder: str, config):
        self.task, self.folder, self.config = task, folder, config
        self.description = self.modality = self.ideas = self.language = ""
        self.comments = self.error = self.reports = ""
        self.codes, self.requirements, self.manual = Codes(folder), None, ""
        self.pictures, self.roster = {}, []

    def open(self) -> None:
        """An empty folder. One that is there already is copied aside first."""
        if os.path.exists(self.folder) and os.listdir(self.folder):
            aside = "{}.{}".format(self.folder, time.strftime("%Y%m%d%H%M%S", time.localtime()))
            shutil.copytree(self.folder, aside)
            print(f"{self.folder} Copied to {aside}")
        if os.path.exists(self.folder):
            shutil.rmtree(self.folder)
        os.mkdir(self.folder)

    def recruited(self, name: str) -> bool:
        def plain(text):
            return text.lower().strip().replace(" ", "").replace("_", "")
        return plain(name) in {plain(n) for n in self.roster}

    def take_requirements(self, reply: str) -> None:
        for found in re.findall(r"```\n(.*?)```", reply, re.DOTALL):
            self.requirements = found
        if self.requirements is not None:
            self._document("requirements.txt", self.requirements)

    def requirements_text(self) -> str:
        return f"requirements.txt\n```\n{self.requirements}\n```\n\n" if self.requirements is not None else ""

    def take_manual(self, reply: str) -> None:
        if reply:
            self.manual = reply
            self._document("manual.md", reply)

    def _document(self, name: str, text: str) -> None:
        with open(os.path.join(self.folder, name), "w", encoding="utf-8") as file:
            file.write(text)
        print(os.path.join(self.folder, name), "Writen")

    def write_meta(self) -> None:
        rows = {"Task": self.task, "Config": self.config, "Roster": ", ".join(self.roster), "Modality": self.modality,
                "Ideas": self.ideas, "Language": self.language, "Code_Version": self.codes.version, "Proposed_images": 0,
                "Incorporated_images": len(self.pictures)}
        with open(os.path.join(self.folder, "meta.txt"), "w", encoding="utf-8") as file:
            file.write("".join(f"{name}:\n{value}\n\n" for name, value in rows.items()))
        print(os.path.join(self.folder, "meta.txt"), "Wrote")
