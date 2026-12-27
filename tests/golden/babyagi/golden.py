"""Golden set for BabyAGI (yoheinakajima/babyagi_archive @ e8726e3): replay fixtures for babyagi.py.

Each case starts the script as a process of its own, in an empty folder, against a scripted model
on localhost, and records what an outside observer can see: every request in order, every wait,
what was printed, how the process ended, and what is left in the results store.

    python golden.py record            # write expected/<case>.json and MANIFEST.sha256
    python golden.py check [CASE ...]  # the seal first, then every case against expected/

    BABYAGI_IMPL    the script to run (default: ./babyagi.py)
    BABYAGI_PYTHON  the interpreter that has its requirements (default: this one)

Nothing upstream is edited. `time.sleep` is replaced from outside, so a wait is recorded and not
sat through, and a run that would not end is stopped after a number of waits given by its case.
The prompts are upstream's text, so they are kept as a hash and a length, with the strings of the
case (`watch`) that were found in them; no upstream text or code is copied here. Everything else
that upstream prints is kept as printed, without colours.

The replies are written by hand, not captured from a live model. The first run needs the network
once: tiktoken fetches its vocabularies and keeps them in TIKTOKEN_CACHE_DIR (default: a folder in
the system's temporary folder).
"""
import hashlib
import http.server
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXPECTED = HERE / "expected"
MANIFEST = HERE / "MANIFEST.sha256"
IMPL = Path(os.environ.get("BABYAGI_IMPL", "babyagi.py")).resolve()
PYTHON = os.environ.get("BABYAGI_PYTHON", sys.executable)
CACHE = os.environ.get("TIKTOKEN_CACHE_DIR", os.path.join(tempfile.gettempdir(), "babyagi-golden-tiktoken"))

# Runs the script as `python babyagi.py` would, with sleeps reported to the harness instead of slept.
LAUNCH = """
import os, runpy, sys, time, urllib.request
class Stopped(BaseException): pass
def sleep(seconds, real=time.sleep):
    if seconds < 1:
        return real(seconds)
    with urllib.request.urlopen(os.environ["HARNESS"] + "/wait/%g" % seconds) as r:
        if r.read() == b"stop":
            sys.stdout.flush()
            raise Stopped("the case's limit of waits")
time.sleep = sleep
for name in filter(None, os.environ.get("HARNESS_HIDE", "").split(",")):
    sys.modules[name] = None
script = sys.argv[1]
sys.argv = sys.argv[1:]
sys.path[0] = os.path.dirname(script)
runpy.run_path(script, run_name="__main__")
"""

DUMP = """
import json, sys, chromadb
from chromadb.config import Settings
c = chromadb.PersistentClient(path="chroma", settings=Settings(anonymized_telemetry=False))
out = {}
for col in c.list_collections():
    got = col.get(include=["documents", "metadatas"])
    out[col.name] = [{"id": i, "document": d, "metadata": m} for i, d, m in
                     sorted(zip(got["ids"], got["documents"], got["metadatas"]), key=lambda r: r[0])]
json.dump(out, sys.stdout)
"""

NONE = "There are no tasks to add at this time."
ENV = {"OPENAI_API_KEY": "scripted", "RESULTS_STORE_NAME": "golden-table",
       "OBJECTIVE": "Plan a garden", "INITIAL_TASK": "Develop a task list"}


def error(status, kind, message="scripted"):
    return {"status": status, "type": kind, "message": message}


# ------------------------------------------------------------------ cases
# script: the model's replies in order (a string, None for a null content, or an error).
# Each turn of the loop asks three times: execute, create tasks, prioritize.
# runs: further starts in the same folder, each with what it changes. waits: when to stop the run.

LONG = "soil " * 1990
CASES = {
    # the loop
    "L01_one_task_then_done": dict(script=["Listed.", NONE, ""], watch=["Plan a garden", "Develop a task list", "Listed."]),
    "L02_new_tasks_are_ranked_and_run": dict(
        script=["Listed.", "1. Buy seeds\n2. Dig beds", "1. Dig beds\n2. Buy seeds",
                "Dug.", NONE, "1. Buy seeds", "Bought.", NONE, ""],
        watch=["Develop a task list", "Buy seeds", "Dig beds", "Listed.", "Dug.", "Bought."]),
    "L03_context_is_five_task_names_not_results": dict(
        script=["Result zero", "\n".join(f"{n}. Job {w}" for n, w in enumerate(
            ("alpha", "bravo", "charlie", "delta", "echo", "foxtrot"), 1)), ""]
        + [r for n in range(6) for r in (f"Result {n + 1}", NONE, "")],
        watch=["Develop a task list"] + [f"Job {w}" for w in ("alpha", "bravo", "charlie", "delta", "echo", "foxtrot")]
        + ["Result zero"] + [f"Result {n}" for n in range(1, 7)]),
    "L04_a_loop_that_feeds_itself_has_no_limit": dict(
        script=[r for n in range(12) for r in (f"Done {n}", f"1. Follow up {n}", "")], waits=12),
    # what the two list replies are read as
    "P01_punctuation_is_removed_from_names": dict(
        script=["ok", "1. Port parser to C++ v2.0, don't touch $HOME/.ssh", "", "ok", NONE, ""],
        watch=["Port parser to C++ v2.0, don't touch $HOME/.ssh", "Port parser to C v20 dont touch HOMEssh"]),
    "P02_creation_drops_lines_it_cannot_read": dict(
        script=["ok", "Here is the list:\n- Bulleted\n1) Bracketed\nPlain\n2. Kept\nStep 3. Kept too\n4.5 hours of digging",
                "", "ok", NONE, "", "ok", NONE, "", "ok", NONE, ""],
        watch=["Bulleted", "Bracketed", "Plain", "Kept", "Kept too", "hours of digging"]),
    "P03_creation_repeats_are_kept": dict(
        script=["ok", "1. Buy seeds\n2. Buy seeds", "", "ok", "1. Buy seeds", "", "ok", NONE, "", "ok", NONE, ""],
        watch=["Buy seeds"]),
    "R01_ranking_that_leaves_a_task_out_deletes_it": dict(
        script=["ok", "1. Buy seeds\n2. Dig beds\n3. Get the permit", "1. Buy seeds\n2. Dig beds",
                "ok", NONE, "1. Dig beds", "ok", NONE, ""], watch=["Buy seeds", "Dig beds", "Get the permit"]),
    "R02_ranking_an_empty_list_can_invent_work": dict(
        script=["ok", NONE, "1. Buy a tractor", "ok", NONE, ""], watch=["Buy a tractor"]),
    "R03_ranking_in_prose_leaves_the_list": dict(
        script=["ok", "1. Buy seeds", "I would start with the seeds", "ok", NONE, ""], watch=["Buy seeds"]),
    "R04_ranking_accepts_a_sentence_as_a_task": dict(
        script=["ok", "1. Buy seeds", "Sure. Here is the list\n1. Buy seeds", "ok", NONE, "1. Buy seeds", "ok", NONE, ""],
        watch=["Here is the list", "Buy seeds"]),
    # results store
    "M01_ranked_ids_restart_and_results_overwrite": dict(
        script=["Result A", "1. Two\n2. Three\n3. Four", "1. Two\n2. Three\n3. Four", "Result B", NONE,
                "1. Three\n2. Four", "Result C", NONE, "1. Four", "Result D", NONE, ""],
        watch=["Develop a task list", "Two", "Three", "Four"]),
    "M02_next_objective_inherits_and_overwrites": dict(
        script=["Beds first.", "1. Buy seeds", "", "Bought.", NONE, "", "Sum done.", NONE, ""],
        runs=[{"OBJECTIVE": "File the taxes", "INITIAL_TASK": "Add up receipts"}],
        watch=["Plan a garden", "File the taxes", "Develop a task list", "Buy seeds", "Add up receipts"]),
    "M03_a_crash_loses_the_task_list": dict(
        script=["ok", "1. Buy seeds\n2. Dig beds", "1. Buy seeds\n2. Dig beds", error(401, "invalid_request_error"),
                "again", NONE, ""], runs=[{}], watch=["Develop a task list", "Buy seeds", "Dig beds"]),
    # nothing judges a result
    "T01_a_refusal_counts_as_a_result": dict(
        script=["I'm sorry, but I can't help with that.", NONE, ""], watch=["I'm sorry, but I can't help with that."]),
    "T02_an_empty_reply_counts_as_a_result": dict(script=["", NONE, ""]),
    # the model call
    "E01_rate_limit_waits_ten_seconds": dict(script=[error(429, "rate_limit"), "ok", NONE, ""]),
    "E02_server_errors_wait_ten_seconds": dict(
        script=[error(500, "server_error"), error(503, "server_error"), "ok", NONE, ""]),
    "E03_an_invalid_request_is_retried_for_ever": dict(
        script=[error(400, "invalid_request_error", "maximum context length")] * 6, waits=6),
    "E04_a_refused_key_ends_the_run": dict(script=[error(401, "invalid_request_error")]),
    "E05_a_null_content_ends_the_run": dict(script=[None]),
    "E06_a_control_token_in_a_result_ends_the_run": dict(script=["The file ends with <|endoftext|> here"]),
    "E07_a_long_result_cuts_off_the_instructions": dict(
        env={"LLM_MODEL": "gpt-4"}, script=[LONG, NONE, ""], watch=["Plan a garden", "Develop a task list", "#. First task"]),
    "E08_a_completion_model_is_not_trimmed": dict(
        env={"LLM_MODEL": "text-davinci-003"}, script=[LONG, NONE, ""],
        watch=["Plan a garden", "Develop a task list", "#. First task"]),
    "E09_an_unknown_gpt_model_still_runs": dict(env={"LLM_MODEL": "gpt-5"}, script=["ok", NONE, ""]),
    # settings
    "C01_no_key": dict(env={"OPENAI_API_KEY": ""}, script=[]),
    "C02_no_store_name": dict(env={"RESULTS_STORE_NAME": ""}, script=[]),
    "C03_no_objective": dict(env={"OBJECTIVE": ""}, script=[]),
    "C04_no_first_task": dict(env={"INITIAL_TASK": ""}, script=[]),
    "C05_older_names_of_the_settings": dict(
        env={"RESULTS_STORE_NAME": None, "TABLE_NAME": "older-table", "INITIAL_TASK": None, "FIRST_TASK": "Older first task",
             "BABY_NAME": "Older", "OPENAI_API_MODEL": "GPT-4", "OPENAI_TEMPERATURE": "0.7"},
        script=["ok", NONE, ""], watch=["Older first task"]),
    "C06_cooperative_mode_in_the_environment_is_ignored": dict(env={"COOPERATIVE_MODE": "local"}, script=["ok", NONE, ""]),
    "C07_an_extension_file_comes_too_late": dict(
        env={"DOTENV_EXTENSIONS": "more.env", "OBJECTIVE": None, "OPENAI_TEMPERATURE": None},
        files={"more.env": "OBJECTIVE=From the file\n"}, script=[]),
    "C08_a_store_without_its_package_is_not_reported": dict(
        env={"PINECONE_API_KEY": "scripted", "PINECONE_ENVIRONMENT": "nowhere"}, hide="pinecone", script=["ok", NONE, ""]),
    "C09_llama_without_its_package_goes_to_openai": dict(
        env={"LLM_MODEL": "llama"}, hide="llama_cpp", script=["ok", NONE, ""]),
    "C10_llama_without_its_package_and_no_key": dict(
        env={"LLM_MODEL": "llama", "OPENAI_API_KEY": ""}, hide="llama_cpp",
        script=[error(401, "invalid_request_error", "no key was sent")]),
    # command line
    "A01_arguments_override": dict(
        env={"ENABLE_COMMAND_LINE_ARGS": "true"}, args=["Paint", "the", "fence", "-t", "Choose a colour", "-n", "Painter", "-4"],
        script=["ok", NONE, ""], watch=["Paint the fence", "Choose a colour", "Plan a garden"]),
    "A02_arguments_are_ignored_unless_enabled": dict(
        args=["Paint", "the", "fence"], script=["ok", NONE, ""], watch=["Paint the fence", "Plan a garden"]),
    "A03_join_without_a_mode_exits_zero": dict(env={"ENABLE_COMMAND_LINE_ARGS": "true"}, args=["-j"], script=[]),
    "A04_distributed_mode_exits_zero": dict(env={"ENABLE_COMMAND_LINE_ARGS": "true"}, args=["-m", "d"], script=[]),
    # a person in place of the model
    "H01_piped_answer_goes_to_the_first_question": dict(
        env={"LLM_MODEL": "human"}, stdin="Listed by hand.", script=[], watch=["Listed by hand.", "Develop a task list"]),
    "H02_no_answer_is_a_finished_run": dict(env={"LLM_MODEL": "human"}, script=[]),
}

# Equal texts are equally near to any question, and the store may then return them in any order:
# every "ok" is made a text of its own.
for case in CASES.values():
    case["script"] = [f"ok {n}" if reply == "ok" else reply for n, reply in enumerate(case["script"])]


# ------------------------------------------------------------------ scripted model


def vector(text):
    """A stand-in embedding: the words of the text counted into 64 places, and one place that differs
    for every text, so that no two are equally near."""
    v = [0.01] * 64 + [hashlib.sha256(text.encode()).digest()[1] / 256]
    for word in re.findall(r"\w+", text.lower()):
        v[hashlib.sha256(word.encode()).digest()[0] % 64] += 1.0
    return v


def prompt_of(text, watch):
    return {"sha256": hashlib.sha256(text.encode()).hexdigest(), "chars": len(text), "found": [w for w in watch if w in text]}


class Model:
    """The scripted endpoint. Keeps one list of events: requests and waits, in order."""

    def __init__(self, case):
        self.script, self.watch = list(case["script"]), case.get("watch", [])
        self.waits, self.events = case.get("waits", 1000), []
        model = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def send(self, status, body):
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                self.send(200, model.wait(self.path))

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                status, out = model.answer(self.path, body)
                self.send(status, json.dumps(out).encode())

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def wait(self, path):
        self.events.append({"wait": float(path.rsplit("/", 1)[1])})
        self.waits -= 1
        return b"stop" if self.waits <= 0 else b"go"

    def answer(self, path, body):
        path = path.removeprefix("/v1")
        if path.endswith("/embeddings"):
            texts = body["input"] if isinstance(body["input"], list) else [body["input"]]
            self.events.append({"embed": [prompt_of(t, self.watch) for t in texts]})
            return 200, {"object": "list", "model": "scripted", "usage": {"prompt_tokens": 0, "total_tokens": 0},
                         "data": [{"object": "embedding", "index": i, "embedding": vector(t)} for i, t in enumerate(texts)]}
        chat = path.endswith("/chat/completions")
        event = {"request": path, **{k: v for k, v in sorted(body.items()) if k not in ("messages", "prompt")}}
        event["prompt"] = [{"role": m["role"], **prompt_of(m["content"], self.watch)} for m in body["messages"]] if chat \
            else prompt_of(body["prompt"], self.watch)
        self.events.append(event)
        reply = self.script.pop(0) if self.script else error(401, "script_exhausted", "THE SCRIPT IS EXHAUSTED")
        if isinstance(reply, dict):
            event["answered"] = reply["status"]
            return reply["status"], {"error": {"message": reply["message"], "type": reply["type"], "param": None, "code": None}}
        choice = {"index": 0, "finish_reason": "stop"}
        choice.update({"message": {"role": "assistant", "content": reply}} if chat else {"text": reply})
        return 200, {"id": "x", "object": "scripted", "created": 0, "model": "scripted", "choices": [choice]}


# ------------------------------------------------------------------ one case


def printed(text):
    """What was printed: no colours, and each prompt as its hash."""
    text = re.sub(r"\x1b\[\d+m", "", text)
    text = re.sub(r"(AGENT PROMPT\*\*\*\*\n)(.*?)(?=\n\n\*\*\*\*TASK|\n   \*\*\* |\n\n\n> COPY|\Z)",
                  lambda m: m[1] + f"<prompt {hashlib.sha256(m[2].encode()).hexdigest()}>", text, flags=re.S)
    text = re.sub(r"(> COPY FOLLOWING TEXT TO CHATBOT\n\n)(.*?)(?=\n\n AFTER PASTING)",
                  lambda m: m[1] + f"<prompt {hashlib.sha256(m[2].encode()).hexdigest()}>", text, flags=re.S)
    return text.split("\n")


def run(case):
    model, starts = Model(case), []
    with tempfile.TemporaryDirectory() as folder:
        for name, text in case.get("files", {}).items():
            Path(folder, name).write_text(text)
        for change in [{}] + case.get("runs", []):
            env = {**ENV, **case.get("env", {}), **change}
            env = {k: v for k, v in env.items() if v is not None}
            env.update(PATH=os.environ["PATH"], HOME=folder, TIKTOKEN_CACHE_DIR=CACHE, PYTHONUTF8="1", COLUMNS="100",
                       OPENAI_API_BASE=model.url + "/v1", HARNESS=model.url, HARNESS_HIDE=case.get("hide", ""),
                       ANONYMIZED_TELEMETRY="False", NO_PROXY="127.0.0.1")
            before = len(model.events)
            p = subprocess.run([PYTHON, "-c", LAUNCH, str(IMPL), *case.get("args", [])], cwd=folder, env=env, text=True,
                               input=case.get("stdin", ""), capture_output=True, timeout=120)
            raised = re.findall(r"^[\w.]*(?:Error|Exception|Stopped): .*", re.sub(r"\x1b\[\d+m", "", p.stderr), flags=re.M)
            starts.append({"events": model.events[before:], "printed": printed(p.stdout), "exit": p.returncode,
                           "ended_by": raised[-1].removeprefix("__main__.") if p.returncode and raised else None})
        store = {}
        if Path(folder, "chroma").exists():
            d = subprocess.run([PYTHON, "-c", DUMP], cwd=folder, capture_output=True, text=True, check=True)
            store = json.loads(d.stdout)
    model.server.shutdown()
    return {"starts": starts, "store": store, "script_left": len(model.script)}


# ------------------------------------------------------------------ record and check


def text_of(out):
    return json.dumps(out, indent=1, ensure_ascii=False, sort_keys=True) + "\n"


def seal():
    return "".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  expected/{p.name}\n" for p in sorted(EXPECTED.glob("*")))


def main(argv):
    mode, only = (argv + ["check"])[0], argv[1:]
    if mode not in ("record", "check") or set(only) - CASES.keys():
        sys.exit(__doc__)
    if mode == "check" and MANIFEST.read_text() != seal():
        was, now = MANIFEST.read_text().splitlines(), seal().splitlines()
        for name in sorted({line.split("  ")[1] for line in set(was) ^ set(now)}):
            print(f"SEAL BROKEN  {name}")
        return 1
    if mode == "check" and {p.stem for p in EXPECTED.iterdir()} != CASES.keys():
        print("the cases here are not the ones in expected/")
        return 1
    if not IMPL.is_file():
        sys.exit(f"no script at {IMPL}: run from the upstream checkout or set BABYAGI_IMPL")
    for folder in IMPL.parents:
        if (folder / ".env").exists():
            sys.exit(f"{folder / '.env'} would be read by the script: move it away first")
    if mode == "record":
        EXPECTED.mkdir(exist_ok=True)
        for name, case in CASES.items():
            (EXPECTED / f"{name}.json").write_text(text_of(run(case)))
        MANIFEST.write_text(seal())
        print(f"{len(CASES)} cases recorded")
        return 0
    names, equal = only or list(CASES), 0
    for name in names:
        want, got = (EXPECTED / f"{name}.json").read_text(), text_of(run(CASES[name]))
        equal += want == got
        if want != got:
            at = next((i for i, (a, b) in enumerate(zip(want.split("\n"), got.split("\n"))) if a != b), 0)
            print(f"DIFFERS  {name}\n  expected {want.split(chr(10))[at].strip()[:160]}\n  got      {got.split(chr(10))[at].strip()[:160]}")
    print(f"{equal}/{len(names)} cases equal")
    return 0 if equal == len(names) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
