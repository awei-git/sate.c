"""The parts one programming item is made of, and the loops the strategies put them in.

    item       the whole of it: pass@k, and what upstream does after that
    tester     asks the model for tests, and draws one
    coder      writes the code, and again while its own tests fail. Before it writes again it asks the
    reflector  why they failed
    runner     code against the item's own tests, for a caller that has the code already
    grader     code against the hidden test. No other part sees that test, or what came of it
"""
import re
import sys
from pathlib import Path

HOME = str(Path(__file__).resolve().parents[1])
if HOME not in sys.path:
    sys.path.append(HOME)

from harness.engine import Part, Unit                # noqa: E402

OMITTED = "Test cases omitted"
NONE = "No self-reflection"


class Counted:
    """The model of a unit: each request is charged where the unit keeps its budget."""

    def __init__(self, model, unit):
        self.model, self.unit = model, unit

    def __getattr__(self, name):
        return getattr(self.model, name)

    def generate_chat(self, *args, **kwargs):
        return self.unit.request(self.model.generate_chat, *args, **kwargs)

    def generate(self, *args, **kwargs):
        return self.unit.request(self.model.generate, *args, **kwargs)


class Item:
    """One item of the dataset, and what the work on it left for its row.

    ONE_PASS(work, turn) is one of pass@k, as the strategy has it; FINISH(work, turn) what the strategy does
    when no further pass will be made. ROUNDS is how often the coder writes in one pass at the most."""

    def __init__(self, item: dict, gen, exe, model, one_pass, *, passes: int, rounds: int = 1, finish=None,
                 reflect: bool = True, omit_tests: bool = False, hidden: dict = {"timeout": 10}, more: tuple = ()):
        self.item, self.gen, self.exe, self.one_pass, self.finish = item, gen, exe, one_pass, finish
        self.passes, self.reflect, self.omit_tests, self.hidden = passes, reflect, omit_tests, hidden
        self.code, self.state, self.solved, self.over = "", (), False, False
        self.reflections, self.implementations, self.test_feedback = [], [], []
        asks = ("tester", "coder", "reflector", "runner", "grader", *(part.name for part in more))
        self.unit = Unit("item-" + re.sub(r"\W+", "-", str(item.get("name", item["entry_point"]))), [
            Part("item", "one item", self._pass, max(1, passes), {"solved": lambda turn, code: (self.solved, "")}, asks),
            Part("tester", "the tests the code is written against", self._draw),
            Part("coder", "the code", self._write, max(1, rounds), {"own-tests": self._own_tests}, ("reflector",)),
            Part("reflector", "why the code failed", self._why),
            Part("runner", "whether code passes its own tests", _as_given, 1, {"own-tests": self._own_tests}),
            Part("grader", "whether code passes the hidden test", _as_given, 1, {"hidden-test": self._hidden}),
            *more])
        self.model = Counted(model, self.unit)

    def run(self):
        self.unit.go()
        return self

    def grade(self, turn, code) -> bool:
        return turn.ask("grader", code=code).ok

    def written(self, turn, tests) -> tuple:
        """The coder's work in one pass: whether its code passes TESTS, and whether that was the first it wrote."""
        before = len(self.implementations)
        back = turn.ask("coder", tests=tests)
        return back.ok, len(self.implementations) == before + 1

    # -- what the parts do

    def _pass(self, turn):
        """`over`: no other pass will be made, solved or not. The engine has no verdict that says so (a check
        that does not hold asks for another attempt while there is one), so the attempts left do nothing."""
        if self.over:
            return self.code
        if self.passes > 0:
            self.one_pass(self, turn)
        if self.solved or turn.attempt >= self.passes:
            self.over = True
        if self.over and self.finish:
            self.finish(self, turn)
        return self.code

    def _draw(self, turn):
        return self.gen.internal_tests(self.item["prompt"], self.model, 1)

    def _write(self, turn):
        """The first time from the prompt alone; after that from the code before, what the tests said of it,
        and why the reflector thinks so."""
        if turn.attempt == 1:
            self.code = self.gen.func_impl(self.item["prompt"], self.model, "simple")
        else:
            why = NONE
            if self.reflect:
                why = turn.ask("reflector", code=self.code, feedback=turn.feedback).answer
            self.code = self.gen.func_impl(func_sig=self.item["prompt"], model=self.model, strategy="reflexion",
                                           prev_func_impl=self.code, feedback=turn.feedback, self_reflection=why)
        self.implementations.append(self.code)
        assert isinstance(self.code, str)
        return self.code

    def _why(self, turn):
        self.reflections.append(self.gen.self_reflection(turn.given["code"], turn.given["feedback"], self.model))
        return self.reflections[-1]

    # -- what is asked of what they deliver

    def _own_tests(self, turn, code):
        if turn.given["tests"] is None:              # a strategy without tests of its own: nothing is asked here
            return True, ""
        if self.omit_tests:
            return False, OMITTED
        passed, feedback, self.state = self.exe.execute(code, turn.given["tests"])
        self.test_feedback.append(feedback)
        return passed, feedback

    def _hidden(self, turn, code):
        return self.exe.evaluate(self.item["entry_point"], code, self.item["test"], **self.hidden), ""


def _as_given(turn):
    return turn.given["code"]
