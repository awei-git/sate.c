"""A live baseline of noahshinn/reflexion @ 218cf0e, recorded once and replayed after that.

Upstream runs unedited over its own two benchmarks, with one local server in place of the model
provider and of the encyclopedia. The server writes each reply on a tape. Replayed, the tape gives the
same replies to upstream or to a conversion, and the first request that is not the recorded one
ends the run: a tape holds the requests in order, each as a sha256.

    export REFLEXION_IMPL=<checkout>             # as for golden.py
    python baseline.py replay                    # every arm: no model, no key, no network
    python baseline.py replay simple react       # some arms only
    python baseline.py record <arm> --work DIR   # needs `ollama serve` with MODEL; continues DIR after a stop
    python baseline.py report                    # the numbers of the recorded arms

Both commands execute code that a model wrote. It runs under macOS `sandbox-exec`: no network but this
server, no writing outside the work folder, nothing read under /Users but the interpreter. Elsewhere,
run it in a container of your own and say so with `--no-sandbox`.

What a tape does not hold: upstream's prompts. A request is its hash. Pages are Wikipedia text (CC BY-SA).
"""

import concurrent.futures
import gzip
import hashlib
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
STORE = HERE / "baseline"
MANIFEST = STORE / "MANIFEST.sha256"

MODEL = "glm-4.7-flash:latest"
DIGEST = "4475827791a269b02c8ec49b1c3bc1abb5846bacf3fae015b75d33986322d8f6"      # of the open weights, Q4_K_M
OLLAMA = "http://127.0.0.1:11434"

HUMANEVAL = "./benchmarks/humaneval-py.jsonl"
ARMS = {"simple": ("simple", 1), "reflexion-2": ("reflexion", 2), "reflexion-10": ("reflexion", 10),
        "react": "ReactAgent", "react-reflexion": "ReactReflectAgent"}
TRIALS = 5
MEMORY = 6_000_000          # kB; generated code that never ends may also never stop growing


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


# ------------------------------------------------------------------ the live side


def post(path, body):
    request = urllib.request.Request(OLLAMA + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=900) as reply:
        return json.load(reply)


def ask_model(body):
    """Upstream's request, sent to the local model.

    A question agent's prompt is a transcript to be continued ("Thought 3:"). The models it was
    written for did that inside a chat; this one answers with a transcript of its own, so such a prompt
    goes to it as plain text. All others go as the chat they are.
    """
    options = {"temperature": body["temperature"], "num_predict": body["max_tokens"], "num_ctx": 8192, "seed": 0, "top_p": 1}
    if body.get("stop"):
        options["stop"] = [body["stop"]] if isinstance(body["stop"], str) else body["stop"]
    common = {"model": MODEL, "stream": False, "think": False, "options": options}
    last = body["messages"][-1]["content"]
    if len(body["messages"]) == 1 and re.search(r"\n(Thought|Action) \d+:$", last):
        reply = post("/api/generate", {**common, "prompt": last, "raw": True})
        text = reply["response"]
    else:
        reply = post("/api/chat", {**common, "messages": body["messages"]})
        text = reply["message"]["content"]
    return {"reply": text, "in": reply.get("prompt_eval_count", 0), "out": reply["eval_count"], "end": reply["done_reason"]}


def ask_encyclopedia(term):
    """What upstream's own Wikipedia store gives for TERM: a page, a text about none, or an error."""
    import requests
    import wikipedia
    from langchain import Wikipedia
    from langchain.docstore.document import Document
    wikipedia.set_user_agent("satec-baseline/1.0 (https://github.com/awei-git/sate.c)")
    for wait in (5, 20, 60, 120, None):
        time.sleep(0.2)
        try:
            found = Wikipedia().search(term)
            return {"page": found.page_content} if isinstance(found, Document) else {"text": found}
        except Exception as error:
            # unreachable, refused, or "an unknown error occurred": the state of the service, not an answer
            if not isinstance(error, (requests.exceptions.RequestException, json.JSONDecodeError)) and type(error) is not wikipedia.WikipediaException:
                return {"error": type(error).__name__}
            print(f"search refused: {error}"[:200], file=sys.stderr, flush=True)
            if wait is None:
                raise
            time.sleep(wait)


# ------------------------------------------------------------------ the tape


class Tape:
    """Replies in the order they were asked for. Past its end, LIVE is asked, if there is one."""

    def __init__(self, entries, live=None, path=None):
        self.entries, self.live, self.path, self.at, self.problem = entries, live, path, 0, None
        self.pages = {sha(e["page"]): e["page"] for e in entries if "page" in e}

    def answer(self, kind, body):
        # an address in a printed object differs from run to run
        request = sha(re.sub(r"0x[0-9a-f]+", "0x", json.dumps([kind, body], sort_keys=True)))
        if self.at < len(self.entries):
            entry = self.entries[self.at]
            if entry["request"] != request:
                self.problem = f"request {self.at + 1} is not the recorded one ({kind}, recorded {entry['kind']})"
                return None
        elif self.live is None:
            self.problem = f"request {self.at + 1} is one more than were recorded ({kind})"
            return None
        else:
            try:
                entry = {"kind": kind, "request": request, **self.live[kind](body)}
            except Exception as error:
                self.problem = f"no reply to record: {type(error).__name__}: {error}"
                return None
            if "page" in entry:
                name = sha(entry["page"])
                if name in self.pages:
                    entry["same_page"] = name
                    del entry["page"]
                else:
                    self.pages[name] = entry["page"]
            self.entries.append(entry)
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        self.at += 1
        return entry


def serve(tape):
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            search = self.path == "/search"
            entry = tape.answer("search" if search else "chat", body)
            if entry is None:
                self.send_error(400)
                return
            if search:
                out = {k: entry[k] for k in ("text", "error", "page") if k in entry}
                if "same_page" in entry:
                    out["page"] = tape.pages[entry["same_page"]]
            else:
                out = {"id": "tape", "object": "chat.completion", "created": 0, "model": body["model"],
                       "usage": {"prompt_tokens": entry["in"], "completion_tokens": entry["out"], "total_tokens": entry["in"] + entry["out"]},
                       "choices": [{"index": 0, "finish_reason": entry["end"], "message": {"role": "assistant", "content": entry["reply"]}}]}
            data = json.dumps(out).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


# ------------------------------------------------------------------ upstream, in a process of its own


def boxed(command, work, port, sandbox):
    if not sandbox:
        return command
    if not shutil.which("sandbox-exec"):
        raise SystemExit("no sandbox-exec here: run this in a container and add --no-sandbox")
    network = f'(allow network-outbound (remote ip "localhost:{port}"))' if port else ""
    interpreter = Path(sys.executable).resolve().parents[1]
    reads = "".join(f'(allow file-read-data (subpath "{p}"))' for p in (interpreter, sys.base_prefix, sys.prefix, impl(), HERE, work))
    profile = (f'(version 1)(allow default)(deny network*){network}(deny file-write*)(allow file-write* (subpath "{work}")'
               f' (literal "/dev/null"))(deny file-read-data (subpath "/Users")){reads}')
    return ["sandbox-exec", "-p", profile, *command]


def impl():
    return Path(os.environ["REFLEXION_IMPL"]).resolve()


def child(args, folder, work, tape, port, sandbox, out):
    """Run one process of an arm. How it ended: "done", or what stopped it."""
    env = {"PATH": "/usr/bin:/bin", "HOME": str(work), "TMPDIR": str(work), "LANG": "en_US.UTF-8", "PYTHONHASHSEED": "0",
           "PYTHONDONTWRITEBYTECODE": "1", "TIKTOKEN_CACHE_DIR": os.environ["TIKTOKEN_CACHE_DIR"], "REFLEXION_IMPL": str(impl()),
           "OPENAI_API_KEY": "none", "OPENAI_API_BASE": f"http://127.0.0.1:{port}/v1", "TAPE": f"http://127.0.0.1:{port}/search"}
    command = [sys.executable, str(Path(__file__).resolve()), *args]
    with open(out, "a", encoding="utf-8") as f:
        p = subprocess.Popen(boxed(command, work, port, sandbox), cwd=folder, env=env, stdout=f, stderr=subprocess.STDOUT)
        while p.poll() is None and not tape.problem:
            time.sleep(0.5)
            size = subprocess.run(["ps", "-o", "rss=", "-p", str(p.pid)], capture_output=True, text=True).stdout.strip()
            if size and int(size) > MEMORY:
                p.kill()
                p.wait()
                return "memory"
        if tape.problem:
            p.kill()
            p.wait()
            raise SystemExit(f"STOP {tape.problem}")
    return "done" if p.returncode == 0 else (work / "ended").read_text() if (work / "ended").exists() else f"exit {p.returncode}"


def start_main(argv):
    """In the child: upstream's main.py as its run script starts it, with the draw of the test made repeatable."""
    import random
    import runpy
    random.seed(0)
    sys.argv = ["main.py", *argv]
    sys.path.insert(0, os.getcwd())
    try:
        runpy.run_path("main.py", run_name="__main__")
        code = 0
    except BaseException as error:              # generated code can raise SystemExit here
        Path(os.environ["HOME"], "ended").write_text(type(error).__name__)
        code = 3
    sys.stdout.flush()
    os._exit(code)                              # a test that never ends would keep the process alive


def start_questions(kind):
    """In the child: the cells of notebooks/ReactQA.ipynb. An agent that raises is left and the next one runs."""
    sys.path.insert(0, os.getcwd())
    import joblib
    import requests
    from langchain.docstore.base import Docstore
    from langchain.docstore.document import Document
    agents = __import__("agents")
    util = __import__("util")

    class Recorded(Docstore):
        def search(self, term):
            found = requests.post(os.environ["TAPE"], json=term).json()
            if "error" in found:
                raise RuntimeError(found["error"])
            return Document(page_content=found["page"]) if "page" in found else found["text"]

    data = joblib.load("data/hotpot-qa-distractor-sample.joblib").reset_index(drop=True)
    everyone = [getattr(agents, kind)(row["question"], row["answer"], docstore=Recorded()) for _, row in data.iterrows()]
    trials = []
    for _ in range(TRIALS):
        raised = {}
        for i, agent in enumerate(everyone):
            if agent.is_correct():
                continue
            try:
                agent.run(**({"reflect_strategy": agents.ReflexionStrategy.REFLEXION} if kind == "ReactReflectAgent" else {}))
            except Exception as error:
                raised[i] = type(error).__name__
        right, wrong, halted = util.summarize_react_trial(everyone)
        trials.append({"right": len(right), "wrong": len(wrong), "halted": len(halted), "raised": raised, "answers": [a.answer for a in everyone],
                       "state": "".join("r" if a.is_correct() else "h" if a.is_halted() else "w" if a.is_finished() else "x" for a in everyone)})
        print(json.dumps({k: trials[-1][k] for k in ("right", "wrong", "halted", "raised")}), flush=True)
    Path(os.environ["HOME"], "trials.json").write_text(json.dumps(trials))


# ------------------------------------------------------------------ an arm


def clean_verdict(item, row, work, sandbox):
    """The logged solution on the hidden test in a new process, without what other items left behind."""
    if "solution" not in row:
        return False
    code = f"from typing import *\n{row['solution']}\n\n{item['test']}\n\ncheck({item['entry_point']})\n"
    try:
        p = subprocess.run(boxed([sys.executable, "-I", "-c", code], work, None, sandbox), cwd=work, env={"PATH": "/usr/bin:/bin"},
                           timeout=20, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return False
    return p.returncode == 0


def run_arm(name, tape, work, sandbox):
    work = Path(work).resolve()
    server = serve(tape)
    port = server.server_address[1]
    out = work / "output.txt"
    out.write_text("")
    if name.startswith("react"):
        ended = child(["_questions", ARMS[name]], impl() / "hotpotqa_runs", work, tape, port, sandbox, out)
        if ended != "done":
            raise SystemExit(f"{name}: {ended}\n{out.read_text()[-1500:]}")
        result = {"trials": json.loads((work / "trials.json").read_text())}
    else:
        strategy, iters = ARMS[name]
        folder = impl() / "programming_runs"
        items = [json.loads(line) for line in (folder / HUMANEVAL).read_text().splitlines()]
        shutil.rmtree(work / "root", ignore_errors=True)
        args = ["--run_name", name, "--root_dir", str(work / "root"), "--dataset_path", HUMANEVAL, "--strategy", strategy, "--language", "py",
                "--model", "gpt-4", "--pass_at_k", "1", "--max_iters", str(iters), "--verbose"]
        log = work / "root" / name / f"humaneval-py._{strategy}_{iters}_gpt-4_pass_at_k_1_py.jsonl"
        while True:
            (work / "ended").unlink(missing_ok=True)
            ended = child(["_main", *args], folder, work, tape, port, sandbox, out)
            if ended == "done":
                break
            # The item ended the whole run (D-05, D-13). Upstream would meet it again on every resume, so it
            # is written down as unsolved and the run is resumed after it.
            done = len(log.read_text().splitlines()) if log.exists() else 0
            if done >= len(items) or ended == "ImportError" or ended == "ModuleNotFoundError":
                raise SystemExit(f"{name}: {ended}\n{out.read_text()[-1500:]}")
            log.parent.mkdir(parents=True, exist_ok=True)
            with open(log, "a", encoding="utf-8") as f:
                f.write(json.dumps({"name": items[done]["name"], "is_solved": False, "ended_the_run": ended}) + "\n")
        rows = [json.loads(line) for line in log.read_text().splitlines()]
        assert [r["name"] for r in rows] == [i["name"] for i in items]
        with concurrent.futures.ThreadPoolExecutor(6) as pool:
            clean = list(pool.map(lambda pair: clean_verdict(*pair, work, sandbox), zip(items, rows)))
        result = {"items": [{"name": r["name"], "solved": r["is_solved"], "solved_in_clean_process": c,
                             "attempts": len(r.get("implementations", [0])), "ended_the_run": r.get("ended_the_run"),
                             "log_row": sha(re.sub(r"0x[0-9a-f]+", "0x", json.dumps(r, sort_keys=True)))} for r, c in zip(rows, clean)]}
    server.shutdown()
    if tape.at != len(tape.entries):
        raise SystemExit(f"STOP {len(tape.entries) - tape.at} recorded requests were never made")
    return result


def load(path):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def record(name, work, sandbox):
    tags = json.load(urllib.request.urlopen(OLLAMA + "/api/tags"))["models"]
    if DIGEST not in [m["digest"] for m in tags if m["name"] == MODEL]:
        raise SystemExit(f"{MODEL} with digest {DIGEST} is not here")
    work = Path(work).resolve()
    work.mkdir(parents=True, exist_ok=True)
    path = work / "tape.jsonl"
    entries = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []
    tape = Tape(entries, {"chat": ask_model, "search": ask_encyclopedia}, path)
    result = run_arm(name, tape, work, sandbox)
    STORE.mkdir(exist_ok=True)
    text = "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in tape.entries)
    (STORE / f"{name}.tape.jsonl.gz").write_bytes(gzip.compress(text.encode(), 9, mtime=0))
    (STORE / f"{name}.json").write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"recorded {name}: {len(tape.entries)} requests")


def seal():
    files = sorted(p for p in STORE.iterdir() if p != MANIFEST)
    return "".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in files)


def replay(name, sandbox):
    work = tempfile.mkdtemp(prefix="baseline-")
    try:
        tape = Tape(load(STORE / f"{name}.tape.jsonl.gz"))
        result = run_arm(name, tape, work, sandbox)
        same = json.loads(json.dumps(result)) == json.loads((STORE / f"{name}.json").read_text(encoding="utf-8"))
        print(f"{'equal' if same else 'DIFF '} {name}: {tape.at}/{len(tape.entries)} requests as recorded; results {'equal' if same else 'differ'}")
        return same
    except SystemExit as stop:
        print(f"DIFF  {name}: {stop}")
        return False
    finally:
        shutil.rmtree(work, ignore_errors=True)


def report():
    for name in ARMS:
        if not (STORE / f"{name}.json").exists():
            continue
        result, tape = json.loads((STORE / f"{name}.json").read_text()), load(STORE / f"{name}.tape.jsonl.gz")
        chats = [e for e in tape if e["kind"] == "chat"]
        print(f"{name}: {len(chats)} model calls, {len(tape) - len(chats)} searches, {sum(e['in'] for e in chats)} tokens in,"
              f" {sum(e['out'] for e in chats)} out, {sum(e['end'] == 'length' for e in chats)} replies cut at the limit")
        if "items" in result:
            rows = result["items"]
            print(f"  solved {sum(r['solved'] for r in rows)}/{len(rows)}, in a clean process {sum(r['solved_in_clean_process'] for r in rows)},"
                  f" ended the run {sum(bool(r['ended_the_run']) for r in rows)}")
            print("  solved by attempts:", {n: sum(r["solved"] for r in rows if r["attempts"] == n) for n in sorted({r["attempts"] for r in rows})},
                  " items by attempts:", {n: sum(r["attempts"] == n for r in rows) for n in sorted({r["attempts"] for r in rows})})
        else:
            for i, t in enumerate(result["trials"], 1):
                print(f"  trial {i}: right {t['right']}, wrong {t['wrong']}, halted {t['halted']}, raised {len(t['raised'])}")


def main(argv):
    os.environ.setdefault("TIKTOKEN_CACHE_DIR", os.path.join(tempfile.gettempdir(), "data-gym-cache"))
    if argv[:1] == ["_main"]:
        return start_main(argv[1:])
    if argv[:1] == ["_questions"]:
        return start_questions(argv[1])
    sandbox = "--no-sandbox" not in argv
    argv = [a for a in argv if a != "--no-sandbox"]
    if argv[:1] == ["report"]:
        return report()
    if argv[:1] in (["record"], ["replay"]):
        import tiktoken
        tiktoken.encoding_for_model("text-davinci-003")         # fetched here once; the child has no network
    if argv[:1] == ["record"] and len(argv) == 4 and argv[1] in ARMS and argv[2] == "--work":
        return record(argv[1], argv[3], sandbox)
    if argv[:1] == ["replay"]:
        intact = MANIFEST.read_text() == seal()
        print(f"seal {'intact' if intact else 'BROKEN'}")
        return 0 if all([replay(name, sandbox) for name in argv[1:] or ARMS]) and intact else 1
    if argv == ["seal"]:
        MANIFEST.write_text(seal())
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
