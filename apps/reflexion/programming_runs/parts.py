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

from harness import guard                            # noqa: E402
from harness.engine import GUARD, Part, Runtime, Unit          # noqa: E402
from utils import enumerate_resume, write_jsonl      # noqa: E402

OMITTED = "Test cases omitted"
NONE = "No self-reflection"


def pending(dataset, log_path):
    return guard.pending(GUARD, dataset, log_path, enumerate_resume)


def solved_before(dataset, log_path, upstream=0):
    """How many of the rows in the log are solved. UPSTREAM is what upstream starts to count from."""
    return guard.solved_before(GUARD, dataset, log_path, upstream)


class Unusable(Exception):
    """No reply held what was asked for, as often as the guard asks."""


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
        if GUARD.box:
            from harness.box import Boxed
            exe = Boxed(exe, Runtime.launch)
        self.item, self.gen, self.exe, self.one_pass, self.finish = item, gen, exe, one_pass, finish
        self.passes, self.reflect, self.omit_tests, self.hidden = passes, reflect, omit_tests, hidden
        self.code, self.state, self.solved, self.over = "", (), False, False
        self.solved_at_the_end = False
        self.notes = []                              # what the guard did, for the row
        self.reflections, self.implementations, self.test_feedback = [], [], []
        asks = ("tester", "coder", "reflector", "runner", "grader", *(part.name for part in more))
        self.unit = Unit("item-" + re.sub(r"\W+", "-", str(item.get("name", item["entry_point"]))), [
            Part("item", "one item", self._pass, max(1, passes), {"solved": lambda turn, code: (self.solved, "")}, asks),
            Part("tester", "the tests the code is written against", self._draw, GUARD.asks, self._usable("test")),
            Part("coder", "the code", self._write, max(1, rounds), {"own-tests": self._own_tests}, ("reflector",)),
            Part("reflector", "why the code failed", self._why, GUARD.asks, self._usable("reflection")),
            Part("runner", "whether code passes its own tests", _as_given, 1, {"own-tests": self._own_tests}),
            Part("grader", "whether code passes the hidden test", _as_given, 1, {"hidden-test": self._hidden}),
            *more])
        self.model = Counted(model, self.unit)

    def run(self):
        try:
            self.unit.go()
        except Unusable as none:
            self._note(str(none))
        if self.unit.stopped:
            self.notes.append(self.unit.stopped)
        return self

    def log(self, log_path) -> None:
        """The item is done: its row, and then what was kept in case it would not be."""
        if self.notes:
            self.item["guard"] = self.notes
        write_jsonl(log_path, [self.item], append=True)
        self.unit.close(forget=True)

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
        return self.unit.keep("tests", self.gen.internal_tests(self.item["prompt"], self.model, 1))

    def _write(self, turn):
        """The first time from the prompt alone; after that from the code before, what the tests said of it,
        and why the reflector thinks so."""
        if turn.attempt == 1:
            self.code = self._readable(self.item["prompt"], self.model, "simple")
        else:
            why = NONE
            if self.reflect:
                why = turn.ask("reflector", code=self.code, feedback=turn.feedback).answer
            self.code = self._readable(func_sig=self.item["prompt"], model=self.model, strategy="reflexion",
                                       prev_func_impl=self.code, feedback=turn.feedback, self_reflection=why)
        self.implementations.append(self.code)
        assert isinstance(self.code, str)
        return self.code

    def _readable(self, *args, **kwargs):
        """The code in a reply. Asked for again here and not by a check: a lifecycle has one way to go round again,
        and this part's is for code that was read and failed its tests."""
        for _ in range(GUARD.asks):
            code = self.gen.func_impl(*args, **kwargs)
            if code is not None or not GUARD.check:
                return code
        raise Unusable(f"no code in {GUARD.asks} replies")

    def _why(self, turn):
        if turn.attempt > 1:                         # in place of the one that said nothing
            self.reflections.pop()
        self.reflections.append(self.gen.self_reflection(turn.given["code"], turn.given["feedback"], self.model))
        return self.reflections[-1]

    # -- what is asked of what they deliver

    def _usable(self, what) -> dict:
        def check(turn, delivered):
            if any(text.strip() for text in ([delivered] if isinstance(delivered, str) else delivered)):
                return True, ""
            if turn.attempt >= GUARD.asks:
                self._note(f"no {what} in {turn.attempt} replies")
            return False, f"no {what}"
        return {"usable": check} if GUARD.check else {}

    def _note(self, what) -> None:
        guard.say(f"{self.unit.name}: {what}")
        self.notes.append(what)

    def _may_run(self, *texts) -> None:
        for text in texts if GUARD.hold else ():
            reaches, mark = guard.reaches(text), guard.fingerprint(text)
            if reaches and mark not in GUARD.approved:
                raise guard.Held(f"{self.unit.name}: held before it is run, for {'; '.join(reaches)}. To let this code "
                                 f"through, add {mark} to `approved`\n{text}")

    def _own_tests(self, turn, code):
        if turn.given["tests"] is None:              # a strategy without tests of its own: nothing is asked here
            return True, ""
        if self.omit_tests:
            return False, OMITTED
        self._may_run(code, "\n".join(turn.given["tests"]))
        passed, feedback, self.state = self.exe.execute(code, turn.given["tests"])
        self.test_feedback.append(feedback)
        met = "" if passed else self.unit.repeated("code", self.implementations.count(code))
        if met:                                      # neither passed nor to be tried again: the engine's word is "unsure"
            self.notes.append(met)
            return None, feedback
        return passed, feedback

    def _hidden(self, turn, code):
        self._may_run(code)
        return self.exe.evaluate(self.item["entry_point"], code, self.item["test"], **self.hidden), ""


def _as_given(turn):
    return turn.given["code"]
