"""The phases: what each one shows to its two roles, and what it does with their conclusion."""
from __future__ import annotations

import os
import re
from collections import Counter, defaultdict

from .guard import Held
from .log import say, summary
from .tools import MISSING

GUI = ("The software should be equipped with graphical user interface (GUI) so that user can visually and graphically use it; so you must "
       "choose a GUI framework (e.g., in Python, you can implement GUI via tkinter, Pygame, Flexx, PyGUI, etc,).")
FACTS = {"task": "task", "description": "description", "modality": "modality", "ideas": "ideas", "language": "language",
         "comments": "comments", "test_reports": "reports", "error_summary": "error"}
SHOWS = {                                            # what a phase's prompt is filled with
    "DemandAnalysis": (),
    "LanguageChoose": ("task", "description", "modality", "ideas"),
    "Coding": ("task", "description", "modality", "ideas", "language", "gui"),
    "CodeComplete": ("task", "modality", "ideas", "language", "codes", "unimplemented_file"),
    "CodeReviewComment": ("task", "modality", "ideas", "language", "codes", "images"),
    "CodeReviewModification": ("task", "modality", "ideas", "language", "codes", "comments"),
    "CodeReviewHuman": ("task", "modality", "ideas", "language", "codes"),
    "TestErrorSummary": ("task", "modality", "ideas", "language", "codes", "test_reports", "exist_bugs_flag"),
    "TestModification": ("task", "modality", "ideas", "language", "test_reports", "error_summary", "codes"),
    "EnvironmentDoc": ("task", "modality", "ideas", "language", "codes"),
    "Manual": ("task", "modality", "ideas", "language", "codes", "requirements"),
}
LOOPS = ("CodeCompleteAll", "CodeReview", "HumanAgentInteraction", "Test")
TRIES = 5                                            # for an unfinished file; counted twice a round, so it allows two


class Phases:
    """The phases of one run over one project. USE(tool, **arguments) is the engine's."""

    def __init__(self, project, talks, config: dict, model, log: str, use, watch):
        self.project, self.talks, self.config, self.model, self.log, self.use = project, talks, config, model, log, use
        self.watch = watch

    # -- one phase

    def run(self, name: str, env: dict, turns: int, reflect: bool, join: str) -> str | None:
        self.look(name, env)
        if name == "CodeReviewHuman" and self._listen(env) == "exit":
            return
        if name == "TestErrorSummary" and "ModuleNotFoundError" in env["test_reports"]:
            conclusion = self._install(env["test_reports"])
        else:
            spec = self.config[name]
            conclusion = self.talks.hold(name, spec["assistant_role_name"], spec["user_role_name"], join.join(spec["phase_prompt"]),
                                         env, turns if turns > 0 else 10, reflect)
        self.conclude(name, env, conclusion)
        return conclusion

    def look(self, name: str, env: dict) -> None:
        """What the phase shows, taken from the project as it is now. For the test that means: the program is started."""
        project = self.project
        if name == "TestErrorSummary":
            self._pictures()
            bug, report = self.use("program.start", folder=project.folder)
        for key in SHOWS[name]:
            env[key] = (getattr(project, FACTS[key]) if key in FACTS else
                        project.codes.text() if key == "codes" else
                        project.requirements_text() if key == "requirements" else
                        ", ".join(project.pictures) if key == "images" else
                        (GUI if project.config.gui_design else "") if key == "gui" else
                        bug if key == "exist_bugs_flag" else "")
        if name == "TestErrorSummary":
            env["test_reports"] = report
            say(f"**[Test Reports]**:\n\n{report}")
        if name == "CodeComplete":
            env["unimplemented_file"] = file = self._unfinished(env)
            env["num_tried"][file] += 1

    def conclude(self, name: str, env: dict, conclusion: str) -> None:
        project = self.project
        if name == "DemandAnalysis":
            if conclusion:
                project.modality = conclusion.lower().replace(".", "").strip()
        elif name == "LanguageChoose":
            project.language = conclusion or "Python"
        elif name in ("Coding", "CodeComplete"):
            self._code(conclusion)
        elif name == "CodeReviewComment":
            project.comments = conclusion
        elif name in ("CodeReviewModification", "CodeReviewHuman", "TestModification"):
            if "```" in conclusion:
                self._code(conclusion, required=False)
            if name == "CodeReviewModification":
                env["modification_conclusion"] = conclusion
        elif name == "TestErrorSummary":
            project.error, project.reports = conclusion, env["test_reports"]
        elif name == "EnvironmentDoc":
            project.take_requirements(conclusion)
            self._summary()
        elif name == "Manual":
            project.take_manual(conclusion)

    # -- a loop over phases

    def loop(self, name: str, rounds: int, inner: list) -> None:
        env = {"cycle_num": rounds}
        if name == "CodeCompleteAll":
            files = [n for n in os.listdir(self.project.folder) if n.endswith(".py")]
            env.update(max_num_implement=TRIES, pyfiles=files, num_tried=defaultdict(int, {n: 0 for n in files}))
        elif name in ("CodeReview", "HumanAgentInteraction"):
            env["modification_conclusion"] = ""
            if name == "HumanAgentInteraction":
                env["comments"] = ""
        seen = Counter()
        for index in range(1, rounds + 1):
            for item in inner:
                env["cycle_index"] = index
                say(f"**[Execute Detail]**\n\nexecute SimplePhase:[{item['phase']}] in ComposedPhase:[{name}], cycle {index}")
                self.look(item["phase"], env)        # and again in `run`: upstream looks twice, so a test starts the program twice
                if self.over(name, env):
                    return
                concluded = self.run(item["phase"], env, item["max_turn_step"], item["need_reflect"].lower() == "true", "\n")
                if self.over(name, env):
                    return
                if concluded and self.watch.again(seen, (item["phase"], concluded), f"round {index} of {name}"):
                    return self._last(name)
        self._last(name, rounds)

    def _last(self, name: str, rounds: int = 0) -> None:
        """The guard's: the program after its last repair is tested too, and one that fails is not delivered."""
        if name == "Test" and self.watch.guard.check:
            bug, report = self.use("program.start", folder=self.project.folder)
            if bug:
                raise Held(f"check: the program still fails after {f'{rounds} rounds of' if rounds else 'its last'} repair: {report.strip()[-300:]}")

    @staticmethod
    def over(name: str, env: dict) -> bool:
        if name == "CodeCompleteAll":
            return env["unimplemented_file"] == ""
        if name == "Test":
            if not env["exist_bugs_flag"]:
                say("**[Test Info]**\n\nAI User (Software Test Engineer):\nTest Pass!\n")
            return not env["exist_bugs_flag"]
        if "<info> finished" in env["modification_conclusion"].lower():      # never: a conclusion comes without its mark
            return True
        return name == "HumanAgentInteraction" and env["comments"].lower() == "exit"

    # -- what they are made of

    def _code(self, reply: str, required: bool = True) -> None:
        codes = self.project.codes
        codes.take(reply)
        if required and not codes.files:
            raise ValueError("No Valid Codes.")
        codes.write()
        self._summary()

    def _summary(self) -> None:
        say(f"**[Software Info]**:\n\n {summary(self.project.folder, self.log, self.model)}")

    def _unfinished(self, env: dict) -> str:
        for name in env["pyfiles"]:
            with open(os.path.join(self.project.folder, name)) as file:
                if any(line.strip() == "pass" for line in file) and env["num_tried"][name] < env["max_num_implement"]:
                    return name
        return ""

    def _pictures(self) -> None:
        project = self.project
        for name in re.findall(r"\w+.png", project.codes.text()):
            project.pictures[name] = name.replace("_", " ")
        for name, wanted in project.pictures.items():
            path = os.path.join(project.folder, name)
            if not os.path.exists(path):
                wanted = wanted.replace(".png", "") if wanted.endswith(".png") else wanted
                print(f"{name}: {wanted}")
                data = self.use("picture.order", name=name, wanted=wanted)
                with open(path, "wb") as file:
                    file.write(data)
                print(f"{path} Downloaded")

    def _install(self, report: str) -> str:
        modules = MISSING.findall(report)
        for module in modules:
            self.use("package.install", module=module)
        say(f"Software Test Engineer found ModuleNotFoundError:\n{report}\n")
        done = ""
        for module in modules:
            done += f"cmd\n```bash\npip install {module}\n```\n"
            say(f"Programmer resolve ModuleNotFoundError by:\n{done}\n")
        return "nothing need to do"

    def _listen(self, env: dict) -> str:
        index, rounds = env["cycle_index"], env["cycle_num"]
        say("**[Human-Agent-Interaction]**\n\nNow you can participate in the development of the software!\n"
            f"The task is:  {self.project.task}\n"
            "Please input your feedback (in multiple lines). It can be bug report or new feature requirement.\n"
            f"You are currently in the #{index} human feedback with a total of {rounds} feedbacks\n"
            "Type 'end' on a separate line to submit.\nYou can type \"Exit\" to quit this mode at any time.\n")
        env["comments"] = said = self.use("person.ask")
        say(f"**[User Provided Comments]**\n\n In the #{index} of total {rounds} comments: \n\n" + said)
        return said.strip().lower()
