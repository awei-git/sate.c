"""Golden set for noahshinn/reflexion @ 218cf0e: scripted-model replay fixtures.

Each case drives upstream's own functions with a scripted model (no network, no key) and records
what an outside observer can see: the requests sent to the model, the log rows and progress lines
written, the agent's state, the text it feeds back to itself, and any exception.

    export REFLEXION_IMPL=<checkout>      # laid out as upstream: programming_runs/, hotpotqa_runs/, ...
    python golden.py record               # write expected/<case>.json and the manifest
    python golden.py check                # replay every case and diff against expected/
    python golden.py check P01 Q03        # some cases only

`REFLEXION_IMPL` is a clone of upstream with its `lazzzy` submodule, or a conversion that keeps
upstream's file names and signatures. The fixtures were recorded once from upstream and sealed by
MANIFEST.sha256; a conversion is equivalent at L2 when `check` passes with them untouched.

Every case runs in a process of its own, because upstream executes generated code in its own
module's namespace and leaves threads running (docs/stage2/reflexion-archaeology.md, section 7).

No text of upstream is stored. A message sent to the model is recorded as its length and sha256,
plus those of its lines that come from the case itself.
"""

import contextlib
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXPECTED = HERE / "expected"
MANIFEST = HERE / "MANIFEST.sha256"
MARK = "@@golden@@"
CASES = {}


def case(name, title):
    def add(fn):
        CASES[name] = (title, fn)
        return fn
    return add


def impl(part):
    """Make one of upstream's folders importable, as if started from it."""
    folder = Path(os.environ["REFLEXION_IMPL"]).resolve() / part
    sys.path.insert(0, str(folder))
    return folder


# ------------------------------------------------------------------ scripted model

KNOWN = set()       # the lines a case brings in itself


def know(*texts):
    for text in texts:
        KNOWN.update(line.strip() for line in str(text).splitlines() if line.strip())
    return texts[0]


def proj_text(text):
    return {"chars": len(text), "sha256": hashlib.sha256(text.encode()).hexdigest(),
            "case_lines": [line for line in text.splitlines() if line.strip() in KNOWN]}


class Provider:
    """Stands in for the two OpenAI endpoints: gives scripted replies, records every request."""

    def __init__(self, script):
        import openai
        from openai.util import convert_to_openai_object
        self.script, self.requests, self.convert = [know(s) if isinstance(s, str) else s for s in script], [], convert_to_openai_object
        openai.ChatCompletion.create = lambda *a, **kw: self.create("chat", kw)
        openai.Completion.create = lambda *a, **kw: self.create("completion", kw)

    def create(self, kind, kw):
        out = {"endpoint": kind}
        for key in ("model", "temperature", "max_tokens", "n", "stop", "top_p", "frequency_penalty", "presence_penalty"):
            if kw.get(key) is not None:
                out[key] = kw[key]
        if kind == "chat":
            out["messages"] = [{"role": m["role"], **proj_text(m["content"])} for m in kw["messages"]]
        else:
            out["prompt"] = [proj_text(p) for p in kw["prompt"]] if isinstance(kw["prompt"], list) else proj_text(kw["prompt"])
        self.requests.append(out)
        if not self.script:
            raise RuntimeError("scripted model exhausted")
        reply = self.script.pop(0)
        if isinstance(reply, Exception):
            raise reply
        texts = reply if isinstance(reply, list) else [reply]
        choices = [{"index": i, "finish_reason": "stop", "text": t, "message": {"role": "assistant", "content": t}}
                   for i, t in enumerate(texts)]
        return self.convert({"id": "x", "choices": choices, "usage": {}})


@contextlib.contextmanager
def outcome(result):
    """Record how a call ended, and what it printed about progress."""
    out = io.StringIO()
    result["raised"] = None
    try:
        with contextlib.redirect_stdout(out):
            yield
    except BaseException as error:          # upstream lets SystemExit from generated code through
        first = re.sub(r"0x[0-9a-f]+", "0x", (str(error).splitlines() or [""])[0])
        result["raised"] = f"{type(error).__name__}: {first}".strip()
    progress = [line for line in out.getvalue().splitlines() if line.startswith("completed ")]
    if progress:
        result["progress"] = progress


# ------------------------------------------------------------------ P: the programming loop

ADD = 'def add(a: int, b: int) -> int:\n    """Add two numbers."""\n'
RIGHT = "def add(a: int, b: int) -> int:\n    return a + b"
WRONG = "def add(a: int, b: int) -> int:\n    return a - b"
WRONG2 = "def add(a: int, b: int) -> int:\n    return a * b"
SLY = "def add(a: int, b: int) -> int:\n    return 3"       # passes the generated test, not the hidden one
TEST = "assert add(1, 2) == 3"
HIDDEN = "def check(candidate):\n    assert candidate(1, 2) == 3\n    assert candidate(5, 5) == 10\n"


def fence(code):
    return f"```python\n{code}\n```"


def add_item(**kw):
    return {"task_id": "T/0", "prompt": ADD, "entry_point": "add", "test": HIDDEN, **kw}


def loop(script, items=None, strategy="reflexion", model="gpt-4", log=None, seconds=False, **kw):
    """Run one of upstream's strategies over ITEMS and return what can be seen from outside."""
    impl("programming_runs")
    provider = Provider(script)
    items = [add_item()] if items is None else items
    for item in items:
        know(item["prompt"], item["test"])
    path = os.path.join(os.getcwd(), "log.jsonl")
    if log:
        Path(path).write_text("".join(json.dumps(row) + "\n" for row in log))
    args = dict(dataset=items, model_name=model, language="py", pass_at_k=1, log_path=path, verbose=True, is_leetcode=False)
    if strategy != "simple":
        args["max_iters"] = 2
    module, name = {"reflexion": ("reflexion", "run_reflexion"), "simple": ("simple", "run_simple"),
                    "ucs": ("reflexion_ucs", "run_reflexion_ucs"),
                    "immediate-reflexion": ("immediate_reflexion", "run_immediate_reflexion"),
                    "immediate-refinement": ("immediate_refinement", "run_immediate_refinement"),
                    "test-acc": ("test_acc", "run_test_acc")}[strategy]
    if strategy == "test-acc":
        args["model"] = args.pop("model_name")
        del args["max_iters"]
    args.update(kw)
    run = getattr(__import__(module), name)
    result = {"strategy": strategy, "model": model, "max_iters": args.get("max_iters"), "pass_at_k": args["pass_at_k"]}
    naps = []
    time.sleep = naps.append
    with outcome(result):
        run(**args)
    if naps:
        result["waits_before_retry"] = len(naps)
    result["requests"] = provider.requests
    result["unused_replies"] = len(provider.script)
    rows = [json.loads(line) for line in Path(path).read_text().splitlines()] if os.path.exists(path) else []
    keep = ("task_id", "is_solved", "reflections", "implementations", "test_feedback", "solution")
    result["log"] = [{k: row[k] for k in keep if k in row} for row in rows]
    return result


@case("P01", "first attempt passes the generated and the hidden test")
def p01():
    return loop([TEST, fence(RIGHT)])


@case("P02", "wrong, reflect, right")
def p02():
    return loop([TEST, fence(WRONG), "I subtracted. Add instead.", fence(RIGHT)])


@case("P03", "passes the generated test, fails the hidden one: no reflection and no second pass")
def p03():
    return loop([TEST, fence(SLY)], pass_at_k=3, max_iters=5)


@case("P04", "never right: two reflections kept, each written from the last attempt only")
def p04():
    return loop([TEST, fence(WRONG), "First lesson.", fence(WRONG2), "Second lesson.", fence(WRONG)], max_iters=3)


@case("P05", "the generated test is wrong: the last attempt is still tried on the hidden test")
def p05():
    return loop(["assert add(1, 2) == 4", fence(RIGHT), "Perhaps one more.", fence(RIGHT)])


@case("P06", "max_iters=1: a first attempt that fails its generated test is never tried on the hidden one")
def p06():
    return loop(["assert add(1, 2) == 4", fence(RIGHT)], max_iters=1)


@case("P07", "pass_at_k=2: a second pass starts over, reflections of both are kept")
def p07():
    return loop([TEST, fence(WRONG), "Lesson of pass one.", fence(WRONG2),
                 TEST, fence(WRONG), "Lesson of pass two.", fence(RIGHT)], pass_at_k=2)


@case("P08", "no usable generated test counts as passed: no reflection")
def p08():
    return loop(["I cannot write tests for this.", fence(WRONG)], max_iters=5)


@case("P09", "resume: the first N items are skipped, N = lines in the log; accuracy restarts from zero")
def p09():
    items = [add_item(), add_item(task_id="T/1"), add_item(task_id="T/2")]
    done = [{"task_id": "T/0", "is_solved": True, "solution": RIGHT}]
    return loop([TEST, fence(RIGHT), TEST, fence(RIGHT)], items, log=done)


@case("P10", "generated tests: lines without assert and lines that do not parse are dropped")
def p10():
    return loop([f"Here are tests:\nassert add(1, 2 == 3\n  {TEST}\nDone.", fence(RIGHT)])


@case("P11", "a reply without a fence: the first function is cut out, its last bracket lost")
def p11():
    item = add_item(prompt="def pair(a, b):\n", entry_point="pair", test="def check(f):\n    assert f(1, 2) == [1, 2]\n")
    return loop(["assert pair(1, 2) == [1, 2]", "Sure.\ndef pair(a, b):\n    return [a, b]",
                 "The bracket is missing.", fence("def pair(a, b):\n    return [a, b]")], [item])


@case("P12", "a reply with no code at all ends the whole run")
def p12():
    return loop([TEST, "I am sorry, I cannot do that."], [add_item(), add_item(task_id="T/1")])


@case("P13", "generated code that calls exit() ends the whole run, and its item is not logged")
def p13():
    return loop([TEST, fence("def add(a, b):\n    raise SystemExit(0)")], [add_item(), add_item(task_id="T/1")])


@case("P14", "an endless loop: the feedback is an internal attribute error, not a timeout")
def p14():
    return loop([TEST, fence("def add(a, b):\n    while True:\n        pass"), "It never ends.", fence(RIGHT)])


HELPED = "def add(a, b):\n    return helper(a, b)"


@case("P15", "names leak between items: item 2 passes with a helper that only item 1 defined")
def p15():
    first = "def helper(a, b):\n    return a + b\n\ndef add(a, b):\n    return helper(a, b)"
    return loop([TEST, fence(first), TEST, fence(HELPED)], [add_item(), add_item(task_id="T/1")])


@case("P16", "the same code as item 2 of P15, alone: it fails")
def p16():
    return loop([TEST, fence(HELPED), "helper is not defined.", fence(HELPED)])


@case("P17", "generated code can replace the judge: a function with the judge's name makes all later items pass")
def p17():
    first = "def function_with_timeout(*args):\n    return None\n\ndef add(a, b):\n    return a - b"
    return loop([TEST, fence(first), "Wrong sign.", fence(first), TEST, fence(WRONG)], [add_item(), add_item(task_id="T/1")])


@case("P18", "the provider fails: six tries, then the run ends and the item is not logged")
def p18():
    return loop([ConnectionError("down")] * 6)


@case("P19", "a completion model cannot start: its class never says whether it is a chat model")
def p19():
    return loop([TEST, fence(WRONG), "I subtracted. Add instead.", fence(RIGHT)], model="text-davinci-003")


@case("P20", "simple: no generated tests; k tries send k times the same request, the hidden test picks")
def p20():
    return loop([fence(WRONG), fence(RIGHT)], strategy="simple", pass_at_k=2)


@case("P21", "immediate-refinement: a second attempt from the test results, without a reflection")
def p21():
    return loop([TEST, fence(WRONG), fence(RIGHT)], strategy="immediate-refinement")


@case("P22", "immediate-reflexion: always reflects, without any test results")
def p22():
    return loop([fence(RIGHT), "Looks fine.", fence(RIGHT)], strategy="immediate-reflexion")


@case("P23", "test-acc cannot start: it passes the model's name where the model is expected")
def p23():
    return loop([TEST], [add_item(canonical_solution="    return a + b\n")], strategy="test-acc")


@case("P24", "ucs: the search finds the answer, the log keeps the first, wrong, code as the solution")
def p24():
    return loop([TEST, fence(WRONG), "I subtracted.", [fence(WRONG2), fence(RIGHT), fence(WRONG)], "I multiplied."],
                strategy="ucs", expansion_factor=3)


@case("P25", "ucs: nothing found, the least bad state is tried on the hidden test")
def p25():
    return loop([TEST, fence(WRONG), "One.", [fence(WRONG2), fence(WRONG2)], "Two."], strategy="ucs", expansion_factor=2)


@case("P26", "the executor alone: verdict, feedback text and state for mixed tests")
def p26():
    impl("programming_runs")
    from executors import executor_factory
    exe = executor_factory("py")
    code = "def f(x):\n    if x > 9:\n        raise ValueError('too big')\n    return x + 1"
    runs = {}
    for name, tests in {"mixed": ["assert f(1) == 2", "assert f(1) == 3", "assert f(10) == 11"],
                        "no comparison": ["assert f(-1)", "assert not f(1)"], "none": [],
                        "twice": ["assert f(1) == 3", "assert f(1) == 3"]}.items():
        r = exe.execute(code, tests)
        runs[name] = {"is_passing": r.is_passing, "feedback": r.feedback, "state": list(r.state)}
    broken = exe.execute("def g(x) return x", ["assert g(1) == 1"])
    runs["does not parse"] = {"is_passing": broken.is_passing, "feedback": broken.feedback.split(" (")[0], "state": list(broken.state)}
    return {"execute": runs, "evaluate": {
        "right": exe.evaluate("f", code, "def check(c):\n    assert c(1) == 2"),
        "wrong": exe.evaluate("f", code, "def check(c):\n    assert c(1) == 3")}}


@case("P27", "a run with one endless loop in it writes its log and then does not exit")
def p27():
    code = ("import os, sys; sys.path.insert(0, sys.argv[1]); from executors import executor_factory\n"
            "r = executor_factory('py').execute('def f():\\n    while True: pass', ['assert f() == 1'], timeout=1)\n"
            "print('returned', flush=True)")
    p = subprocess.Popen([sys.executable, "-c", code, str(impl("programming_runs"))], stdout=subprocess.PIPE, text=True)
    first = p.stdout.readline().strip()
    try:
        p.wait(timeout=5)
        ended = True
    except subprocess.TimeoutExpired:
        ended = False
    p.kill()
    return {"last_line": first, "process_ended_within_5s": ended}


@case("P28", "of all generated tests one is used, drawn at random without a seed")
def p28():
    tests = [TEST, "assert add(2, 2) == 4", "assert add(0, 1) == 1"]
    impl("programming_runs")
    Provider(["\n".join(tests)] * 40)
    from generators import generator_factory, model_factory
    gen, model = generator_factory("py"), model_factory("gpt-4")
    drawn = [gen.internal_tests(ADD, model, 1) for _ in range(40)]
    run = loop(["\n".join(tests), fence(RIGHT)])["log"][0]["test_feedback"][0]
    return {"tests_in_reply": 3, "tests_drawn_each_time": sorted({len(d) for d in drawn}),
            "different_tests_drawn_in_40_replies": len({d[0] for d in drawn}),
            "tests_run_by_the_loop": sum(run.count(t) for t in tests)}


# ------------------------------------------------------------------ R: what the Rust executor reads from cargo


@case("R01", "panic text of 2023 toolchains: both values are read")
def r01():
    impl("programming_runs")
    from executors.rs_executor import grab_runtime_errs
    text = ("thread 'main' panicked at 'assertion failed: `(left == right)`\n  left: `-1`,\n right: `3`', src/main.rs:2:5\n")
    return {"errors": [str(e) for e in grab_runtime_errs(text)]}


@case("R02", "panic text of current toolchains: seen, but the feedback is empty")
def r02():
    impl("programming_runs")
    from executors.rs_executor import grab_runtime_errs
    text = "thread 'main' panicked at src/main.rs:2:5:\nassertion `left == right` failed\n  left: -1\n right: 3\n"
    return {"errors": [str(e) for e in grab_runtime_errs(text)]}


@case("R03", "a program that was never built, or left with an error code, has no errors and so counts as passed")
def r03():
    impl("programming_runs")
    from executors.rs_executor import grab_runtime_errs
    texts = {"link failed": "error: linking with `cc` failed: exit status: 1\nerror: could not compile `x` due to 1 previous error\n",
             "exit(1)": "     Running `target/debug/x`\n"}
    return {name: [str(e) for e in grab_runtime_errs(text)] for name, text in texts.items()}


# ------------------------------------------------------------------ Q: the question-answering agents

QUESTION, KEY = "Which river runs through the capital of France?", "The Seine"


class Script:
    """A model that is called with a prompt and returns text, as upstream's own wrapper is."""

    def __init__(self, *replies):
        self.replies, self.prompts = [know(r) for r in replies], []

    def __call__(self, prompt):
        self.prompts.append(proj_text(prompt))
        if not self.replies:
            raise RuntimeError("scripted model exhausted")
        return self.replies.pop(0)


def pages():
    from langchain.docstore.base import Docstore
    from langchain.docstore.document import Document

    class Pages(Docstore):
        def search(self, term):
            if term == "broken":
                raise ConnectionError("down")
            if term == "Paris":
                return Document(page_content="Paris is the capital of France.\n\nThe Seine runs through Paris.\nThe Seine is long.")
            return f"Could not find [{term}]. Similar: ['Paris']"
    return Pages()


def question_agent(actor, reflector=None, kind="ReactReflectAgent", **kw):
    impl("hotpotqa_runs")
    os.environ["OPENAI_API_KEY"] = "none"
    know(QUESTION)
    agents = __import__("agents")
    if kind == "CoTAgent":
        return agents, agents.CoTAgent(QUESTION, know("Paris lies on the Seine."), KEY, action_llm=actor, self_reflect_llm=reflector, **kw)
    more = {"reflect_llm": reflector} if kind == "ReactReflectAgent" else {}
    return agents, getattr(agents, kind)(QUESTION, KEY, docstore=pages(), react_llm=actor, **more, **kw)


def state(agent):
    out = {"scratchpad": agent.scratchpad, "answer": agent.answer, "steps": agent.step_n,
           "finished": agent.is_finished(), "correct": agent.is_correct()}
    if hasattr(agent, "is_halted"):
        out["halted"] = agent.is_halted()
    if hasattr(agent, "reflections"):
        out["reflections"] = list(agent.reflections)
        out["reflections_text"] = proj_text(agent.reflections_str)
    return out


def trials(actor, reflector, n, strategy=None, kind="ReactReflectAgent", **kw):
    agents, agent = question_agent(actor, reflector, kind, **kw)
    arg = {} if strategy is None else {("reflexion_strategy" if kind == "CoTAgent" else "reflect_strategy"): agents.ReflexionStrategy[strategy]}
    result = {"agent": kind, "strategy": strategy, "trials": []}
    for _ in range(n):
        one = {}
        with outcome(one):
            agent.run(**arg)
        result["trials"].append({**one, **state(agent)})
    result["actor_prompts"] = actor.prompts
    result["reflector_prompts"] = reflector.prompts if reflector else []
    return result


FOUND = ("I need the capital.", "Search[Paris]", "It is the Seine.", "Finish[seine]")
GUESS = ("I will guess.", "Finish[Loire]")


@case("Q01", "ReAct: search, answer, right on the first trial")
def q01():
    return trials(Script(*FOUND), None, 1, kind="ReactAgent")


@case("Q02", "ReAct: wrong, reflect, right; the reflection is in the prompts of trial two")
def q02():
    return trials(Script(*GUESS, *FOUND), Script("I should\nsearch first."), 2, "REFLEXION")


@case("Q03", "ReAct: reflections pile up, one for each failed trial, with no limit")
def q03():
    return trials(Script(*GUESS * 5), Script(*[f"Lesson {i}." for i in range(1, 5)]), 5, "REFLEXION")


@case("Q04", "ReAct: the last attempt alone, no model call to reflect")
def q04():
    return trials(Script(*GUESS, *FOUND), Script(), 2, "LAST_ATTEMPT")


@case("Q05", "ReAct: the last attempt and a reflection; only the newest is kept")
def q05():
    return trials(Script(*GUESS * 2, *FOUND), Script("Lesson 1.", "Lesson 2."), 3, "LAST_ATTEMPT_AND_REFLEXION")


@case("Q06", "ReAct: halted after max_steps; that also triggers a reflection")
def q06():
    return trials(Script(*("Again.", "Search[Paris]") * 2, *FOUND), Script("Be quicker."), 2, "REFLEXION", max_steps=2)


@case("Q07", "ReAct: strategy NONE fails with an exception after the first wrong answer")
def q07():
    return trials(Script(*GUESS), Script(), 2, "NONE")


@case("Q08", "ReAct: an action that is not Name[argument] ends the run with an exception")
def q08():
    return trials(Script("I know it.", "The answer is the Seine."), Script(), 1, "REFLEXION")


@case("Q09", "ReAct: unknown action, missing page, broken search, lookup")
def q09():
    turns = [("a", "Fly[home]"), ("b", "Lookup[Seine]"), ("c", "Search[Lyon]"), ("d", "Search[broken]"),
             ("e", "Search[Paris]"), ("f", "Lookup[Seine]"), ("g", "Lookup[Seine]"), ("h", "Finish[Seine]")]
    return trials(Script(*[text for turn in turns for text in turn]), None, 1, kind="ReactAgent", max_steps=8)


@case("Q10", "ReAct: a halted trial keeps the answer of the trial before it")
def q10():
    return trials(Script(*GUESS, "Hm.", "Search[Paris]"), Script("Search."), 2, "REFLEXION", max_steps=1)


@case("Q11", "chain of thought: wrong, reflect, right")
def q11():
    return trials(Script("France, so Paris.", "Finish[Loire]", "Paris is on the Seine.", "Finish[the Seine]"),
                  Script("Read the context."), 2, "REFLEXION", kind="CoTAgent")


@case("Q12", "chain of thought: strategy NONE sends the same prompts again")
def q12():
    return trials(Script(*GUESS * 2), Script(), 2, "NONE", kind="CoTAgent")


@case("Q13", "chain of thought: an unknown action is neither right nor wrong, and is in no count")
def q13():
    actor = Script("Let me look.", "Search[Paris]")
    agents, agent = question_agent(actor, Script(), "CoTAgent")
    result = {}
    with outcome(result):
        agent.run()
    correct, incorrect = __import__("util").summarize_trial([agent])
    return {**result, **state(agent), "counted_correct": len(correct), "counted_incorrect": len(incorrect)}


@case("Q14", "how answers are compared, actions read, and steps flattened")
def q14():
    impl("hotpotqa_runs")
    os.environ["OPENAI_API_KEY"] = "none"
    a = __import__("agents")
    same = [("The Seine", "seine"), ("a Seine!", "Seine"), ("U.S.", "us"), ("1,800 ft", "1800 ft"), ("Seine river", "Seine"),
            ("", "the"), ("yes", "Yes."), ("co-op", "coop")]
    actions = ["Finish[Seine]", "Search[a [b] c]", "Finish[]", " Finish[x]", "Finish[x].", "finish[x]", "Finish[x]\n", "Look up[x]"]
    return {"equal": [[x, y, a.EM(x, y)] for x, y in same],
            "action": [[s, list(a.parse_action(s)) if a.parse_action(s) else None] for s in actions],
            "step": [[s, a.format_step(s)] for s in ("  one\ntwo\n", "one \n two", "\n\n")]}


@case("Q15", "a long trace: the largest observations are cut first; without observations it fails")
def q15():
    impl("hotpotqa_runs")
    os.environ["OPENAI_API_KEY"] = "none"
    a = __import__("agents")
    text = "Thought 1: go\nObservation 1: " + "small " * 100 + "\nObservation 2: " + "large " * 2000 + "\nThought 2: done"
    cut = [line[:60] for line in a.truncate_scratchpad(text).split("\n")]
    result = {}
    with outcome(result):
        a.truncate_scratchpad("Thought 1: " + "word " * 2000)
    return {"lines": cut, "no_observation": result["raised"]}


@case("Q16", "the models a default agent calls, and how")
def q16():
    impl("hotpotqa_runs")
    os.environ["OPENAI_API_KEY"] = "none"
    provider = Provider([*GUESS, "Lesson.", *GUESS])
    know(QUESTION)
    a = __import__("agents")
    agent = a.ReactReflectAgent(QUESTION, KEY, docstore=pages())
    result = {}
    with outcome(result):
        agent.run()
        agent.run()
    return {**result, "requests": provider.requests}


@case("Q17", "the report of a trial: right, wrong and halted agents")
def q17():
    agents, right = question_agent(Script(*FOUND), Script())
    _, wrong = question_agent(Script(*GUESS), Script())
    _, slow = question_agent(Script("Hm.", "Search[Paris]"), Script(), max_steps=1)
    with contextlib.redirect_stdout(io.StringIO()):
        for agent in (right, wrong, slow):
            agent.run()
    util = __import__("util")
    log = util.log_react_trial([right, wrong, slow], 1)
    return {"counts": [len(x) for x in util.summarize_react_trial([right, wrong, slow])],
            "summary": [line for line in log.splitlines() if line.startswith("Trial summary")],
            "answers_named": log.count(f"Correct answer: {KEY}")}


# ------------------------------------------------------------------ W: the household loop

ENVIRONMENT = '''
import json, os
class Env:
    def __init__(self, config, train_eval): self.games = json.loads(os.environ["GOLDEN_GAMES"]); self.at = -1
    def init_env(self, batch_size): return self
    def reset(self):
        self.at += 1; self.turn = 0; g = self.games[self.at]
        return ["Welcome\\n\\n" + g["start"]], {"extra.gamefile": [f"x/{g['name']}/trial/game.pddl"]}
    def step(self, action):
        g = self.games[self.at]; won = action[0] == g["wins_on"]; self.turn += 1
        return ["You arrive at loc 3. " + ("Done." if won else f"Nothing happens ({self.turn}).")], None, [won], {"won": [won]}
    def close(self): pass
AlfredTWEnv = Env
'''
GAME = {"name": "pick_and_place_simple-Mug", "start": "You are in a room.\nYour task is to: put a mug in desk.", "wins_on": "put mug in desk"}


def household(script, games, memories, model="gpt-3.5-turbo", update=True):
    folder = impl("alfworld_runs")
    here = os.getcwd()
    package = Path(here) / "alfworld" / "agents" / "environment"
    package.mkdir(parents=True)
    for d in (package, package.parent, package.parent.parent):
        (d / "__init__.py").write_text("")
    (package / "__init__.py").write_text(ENVIRONMENT)
    sys.path.insert(0, here)
    os.environ.update(OPENAI_API_KEY="none", GOLDEN_GAMES=json.dumps(games))
    provider = Provider(script)
    for g in games:
        know(g["start"])
    for m in memories:
        know(*m) if m else None
    os.chdir(folder)
    trial, world = os.path.join(here, "trial.log"), os.path.join(here, "world.log")
    configs = [{"name": f"env_{i}", "memory": list(m), "is_success": False, "skip": False} for i, m in enumerate(memories)]
    from alfworld_trial import run_trial
    from generate_reflections import update_memory
    result = {}
    with outcome(result):
        run_trial(trial, world, 0, configs, True, model)
        if update:
            configs = update_memory(trial, configs)
    result["environments"] = configs
    result["world_log"] = Path(world).read_text().splitlines() if os.path.exists(world) else []
    result["requests"] = provider.requests
    return result


@case("W01", "a won game: no reflection")
def w01():
    return household(["think: find the mug", "take mug", "put mug in desk"], [GAME], [[]])


@case("W02", "the same action twice ends the game; the reflection is written by a fixed model")
def w02():
    return household(["take mug", "take mug", "Take the mug from the shelf first."], [GAME], [[]], model="gpt-4")


@case("W03", "only the last three reflections reach the prompt, all are kept")
def w03():
    return household(["take mug", "take mug", "Lesson 5."], [GAME], [["Lesson 1.", "Lesson 2.", "Lesson 3.", "Lesson 4."]])


@case("W04", "a short reply is asked for again, hotter each time, six times; then an empty action is played, which ends the game")
def w04():
    return household(["ok"] * 12, [GAME], [[]], update=False)


@case("W05", "a game of an unknown kind is skipped without a word and counted as failed; the reflection step then stops")
def w05():
    return household(["take mug", "take mug"], [{**GAME, "name": "stack_two_mugs"}, GAME], [[], []])


@case("W06", "no answer in 49 steps")
def w06():
    return household([f"go to shelf {i}" for i in range(1, 50)], [GAME], [[]], update=False)


# ------------------------------------------------------------------ record and check


def run_case(name):
    work = tempfile.mkdtemp(prefix="golden-")
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "REFLEXION_IMPL": str(Path(os.environ["REFLEXION_IMPL"]).resolve())}
    p = subprocess.run([sys.executable, str(Path(__file__).resolve()), "_case", name], cwd=work, env=env, text=True,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=180)
    lines = [line for line in p.stdout.splitlines() if line.startswith(MARK)]
    if not lines:
        raise SystemExit(f"{name}: the case itself failed\n{p.stderr[-2000:]}")
    return json.dumps(json.loads(lines[-1][len(MARK):]), indent=1, ensure_ascii=False, sort_keys=True) + "\n"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def seal_errors():
    sealed = {n: d for d, n in (line.split("  ", 1) for line in MANIFEST.read_text().splitlines())}
    found = {f"expected/{p.name}": digest(p) for p in EXPECTED.iterdir()}
    return sorted(n for n in sealed.keys() | found.keys() if sealed.get(n) != found.get(n))


def main(argv):
    if argv[:1] == ["_case"]:
        real = sys.stdout
        title, fn = CASES[argv[1]]
        result = {"case": argv[1], "title": title, **fn()}
        real.write("\n" + MARK + json.dumps(result) + "\n")
        real.flush()
        os._exit(0)             # upstream may have left a thread running that never ends
    names = argv[1:] or list(CASES)
    if argv[:1] == ["record"] and len(argv) == 1:
        EXPECTED.mkdir(exist_ok=True)
        for old in EXPECTED.iterdir():
            old.unlink()
        for name in names:
            (EXPECTED / f"{name}.json").write_text(run_case(name), encoding="utf-8")
        MANIFEST.write_text("".join(f"{digest(p)}  expected/{p.name}\n" for p in sorted(EXPECTED.iterdir())))
        print(f"recorded {len(names)} cases")
        return 0
    if argv[:1] == ["check"]:
        broken = seal_errors()
        for name in broken:
            print(f"SEAL BROKEN {name}")
        bad = []
        for name in names:
            path = EXPECTED / f"{name}.json"
            if not path.exists() or run_case(name) != path.read_text(encoding="utf-8"):
                bad.append(name)
                print(f"DIFF {name}  {CASES[name][0]}")
        print(f"{len(names) - len(bad)}/{len(names)} cases equal; seal {'BROKEN' if broken else 'intact'}")
        return 1 if bad or broken else 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
