"""Golden set for ChatDev 1.0 @ 31fd994, cut to its default chain: scripted-model replay fixtures.

Each case starts upstream's own `run.py` as a program, with nothing patched. Upstream reads the
model's address from the variable BASE_URL; here that is a small server on this machine, which
answers with a prepared list of replies and writes down every request. Recorded per case: the
requests, the exit code and the error it ended with, the files in the software folder, the summary
upstream logs at the end, how often the generated program was started, and what it did outside its folder.

    python golden.py record [CASE ...]
    python golden.py check  [CASE ...]
    CHATDEV_ROOT=<checkout> CHATDEV_PYTHON=<python> python golden.py check

CHATDEV_ROOT is the checkout to test (default: the working directory): upstream, or a conversion that
keeps the command line of `run.py`, CompanyConfig/ and WareHouse/. CHATDEV_PYTHON is the Python that
has its requirements (default: this one). Only the standard library is needed here. Each case runs in
its own copy; `pip` is a stand-in that only writes down what it was asked for. Replies are written by
hand, not captured from a live model. tiktoken downloads its table the first time it is used.
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXPECTED = HERE / "expected"
ROOT = Path(os.environ.get("CHATDEV_ROOT", ".")).resolve()
PYTHON = os.environ.get("CHATDEV_PYTHON", sys.executable)
LEAVE_OUT = {".git", "WareHouse", "MultiAgentEbook", '"MultiAgentEbook', "SRDD", "misc", "readme", "static", "__pycache__"}
LIMIT = 180          # seconds for one run

# ---- replies ---------------------------------------------------------------------------------

FAIL = {"status": 400}       # the service refuses this one request


def block(name, code, lang="python"):
    return f"{name}\n```{lang}\n{code}\n```\n"


COUNT = "open('../../runs.txt', 'a').write('x')\n"        # one mark each time the program is started
GOOD = block("main.py", COUNT + "print('hi')")
CRASH = block("main.py", COUNT + "raise ValueError('boom')")
START = ["<INFO> Application", "<INFO> Python"]
REVIEW = ["Add a docstring.", "Nothing to change."] * 3
DOCS = ["requirements.txt\n```\nnone\n```\n", "requirements.txt\n```\nnone\n```\n", "# Manual\nRun main.py."]
FIX = ["The error is ValueError.", CRASH]


def chain(code=GOOD, complete=(), review=REVIEW, human=(), test=(), docs=DOCS):
    return [*START, code, *complete, *review, *human, *test, *docs]


# name: replies, then what differs from a plain run (options, config, stdin, files, model answers)
CASES = {
    "C01_whole_chain": {"script": chain()},
    "C02_two_roles_talk_until_info": {"script": [
        "I suggest an application.", "I suggest a website.", "Then an application.\n<INFO> Application",
        "Python fits.", "Agreed.\n<INFO> Python", GOOD, *REVIEW, *DOCS]},
    "C03_no_agreement_in_ten_turns_then_reflection": {"script": [
        *[f"Opinion {i}." for i in range(20)], "PowerPoint", "<INFO> Python", GOOD, *REVIEW, *DOCS]},
    "C04_info_mid_reply_is_not_an_end": {"script": [
        "<INFO> Website\nThat is my view.", "Fine.\n<INFO> Application", "<INFO> Python", GOOD, *REVIEW, *DOCS]},
    "C05_reply_without_code_ends_the_run": {"script": [*START, "I cannot write that."]},
    "C06_names_lowercased_folders_dropped": {"script": chain(
        block("src/Board.py", "X = 1") + block("my-tool.py", "Y = 2") + GOOD)},
    "C07_block_with_the_letters_CODE_is_dropped": {"script": chain(
        block("keys.py", "EXIT_CODE = 3\nKEYS = {}") + block("main.py", COUNT + "import keys\nprint(keys.EXIT_CODE)".replace("_CODE", "_code")),
        test=["<INFO> Finished"] * 3)},
    "C08_second_main_block_replaces_the_first": {"script": chain(
        block("game.py", COUNT + "print('game')\nif __name__ == '__main__':\n    print('a')")
        + block("server.py", COUNT + "print('server')\nif __name__ == '__main__':\n    print('b')"))},
    "C09_blank_lines_removed_inside_strings": {"script": chain(block("main.py", COUNT + "TEXT = '''one\n\n\ntwo'''\nprint(TEXT)"))},
    "C10_unfinished_file_completed": {"script": chain(
        block("main.py", COUNT + "def f():\n    pass\nf()"), complete=[GOOD])},
    "C11_unfinished_file_never_completed": {"script": chain(
        block("main.py", COUNT + "def f():\n    pass\nf()"),
        complete=[block("main.py", COUNT + "def f():\n    pass\nf()")] * 3)},
    "C12_review_finished_does_not_stop_the_review": {"script": chain(review=["<INFO> Finished"] * 6)},
    "C13_review_changes_are_written": {"script": chain(review=[
        "Print more.", block("main.py", COUNT + "print('more')"), "Add a file.", block("extra.py", "Z = 1"),
        "Good.", "Nothing to change."])},
    "C14_crash_is_reported_then_fixed": {"script": chain(CRASH, test=["The error is ValueError.", GOOD])},
    "C15_crash_never_fixed_ends_as_a_normal_run": {"script": chain(CRASH, test=FIX * 3)},
    "C16_fix_of_the_last_round_is_not_run": {"script": chain(CRASH, test=[*FIX * 2, "Found it.", block("main.py", COUNT + "raise KeyError('new')")])},
    "C17_syntax_error_passes_the_test": {"script": chain(block("main.py", COUNT + "print('hi'"))},
    "C18_exit_code_one_passes_the_test": {"script": chain(block("main.py", COUNT + "import sys\nsys.exit('cannot open the board')"))},
    "C19_no_main_file_passes_the_test": {"script": chain(block("tool.py", "print('hi')"))},
    "C20_program_still_running_is_stopped_and_passes": {"script": chain(
        block("main.py", COUNT + "import time\ntime.sleep(60)\nraise ValueError('late')"))},
    "C21_missing_module_is_installed_through_a_shell": {"script": chain(
        block("main.py", COUNT + "import surely_not_there"), test=["<INFO> Finished"] * 3)},
    "C22_module_name_reaches_the_shell": {"script": chain(
        block("main.py", COUNT + "raise ModuleNotFoundError(\"No module named 'x;touch${IFS}injected'\")"),
        test=["<INFO> Finished"] * 3)},
    "C23_program_writes_outside_its_folder": {"script": chain(block("main.py", COUNT + "open('../../outside.txt', 'w').write('x')"))},
    "C24_project_name_with_a_space_is_never_tested": {"script": chain(CRASH), "options": {"--name": "My Game"}},
    "C25_picture_in_code_is_ordered_at_another_address": {"script": chain(block("main.py", COUNT + "ICON = 'red_ball.png'"))},
    "C26_requirements_with_a_language_tag_are_lost": {"script": chain(docs=["x", "requirements.txt\n```text\nflask\n```\n", "# Manual"])},
    "C27_retry_sends_the_message_twice": {"script": [FAIL, *chain()]},
    "C28_service_refuses_five_times": {"script": [FAIL] * 5},
    "C29_task_over_the_limit_ends_the_run": {"script": [], "options": {"--task": "word " * 17000}},
    "C30_gpt4o_long_task_asks_for_negative_tokens": {"script": chain(), "options": {"--task": "word " * 5000, "--model": "GPT_4O"}},
    "C31_unknown_config_is_the_default": {"script": chain(), "options": {"--config": "Humann"}},
    "C32_other_files_in_warehouse_are_deleted": {"script": chain(), "warehouse": {"notes.txt": "mine\n", "keep.log": "a\n"}},
    "C33_human_feedback_then_exit": {"script": chain(human=[block("main.py", COUNT + "print('blue')")]),
                                     "options": {"--config": "Human"}, "stdin": "make it blue\nend\nexit\n"},
    "C34_human_mode_with_nobody_there": {"script": chain(), "options": {"--config": "Human"}, "stdin": ""},
}

# ---- the service -----------------------------------------------------------------------------


def clip(text, limit=240):
    """Long texts are held by hash, with the two ends, so that a prompt of upstream is not copied here."""
    if len(text) <= limit:
        return text
    return {"sha256": hashlib.sha256(text.encode()).hexdigest(), "chars": len(text), "head": text[:60], "tail": text[-120:]}


def service(script):
    seen, left, lock = [], list(script), threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send(self, status, body, kind="application/json"):
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            seen.append({"get": self.path})
            self.send(200, b"picture", "image/png")

        def do_POST(self):
            asked = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            with lock:
                if self.path.endswith("/images/generations"):
                    seen.append({"path": self.path, "asked": asked})
                    url = f"http://127.0.0.1:{self.server.server_port}/picture.png"
                    return self.send(200, json.dumps({"created": 0, "data": [{"url": url}]}).encode())
                reply = left.pop(0) if left else FAIL
                messages = [{m["role"]: clip(m["content"])} for m in asked.pop("messages")]
                seen.append({"path": self.path, "max_tokens": asked.pop("max_tokens"), "settings": asked, "messages": messages,
                             "reply": "refused" if reply is FAIL else clip(reply)})
            if reply is FAIL:
                return self.send(400, b'{"error": {"message": "refused", "type": "invalid_request_error"}}')
            self.send(200, json.dumps({
                "id": "golden", "object": "chat.completion", "created": 0, "model": asked["model"],
                "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": reply}}],
                "usage": {"prompt_tokens": 1000, "completion_tokens": 100, "total_tokens": 1100}}).encode())

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, seen, left


# ---- one case --------------------------------------------------------------------------------


def executable(path, text):
    path.write_text(text)
    path.chmod(0o755)


def files_in(folder, tidy):
    out = {}
    for p in sorted(folder.rglob("*")):
        if p.is_file() and "__pycache__" not in p.parts:
            text = tidy(p.read_bytes().decode("utf-8", "replace"))
            name = tidy(str(p.relative_to(folder)))
            out[name] = "(the log)" if name.endswith(".log") else clip(text, 700)
    return out


def run_case(name):
    case = CASES[name]
    server, seen, left = service(case["script"])
    base = Path(tempfile.mkdtemp(prefix="chatdev-golden-")).resolve()
    try:
        root, tools = base / "up", base / "tools"
        shutil.copytree(ROOT, root, ignore=lambda _, names: LEAVE_OUT & set(names))
        (root / "WareHouse").mkdir()
        for file, text in case.get("warehouse", {}).items():
            (root / "WareHouse" / file).write_text(text)
        before = {p.name for p in root.iterdir()}
        tools.mkdir()
        executable(tools / "python3", f'#!/bin/sh\nexec "{PYTHON}" "$@"\n')
        executable(tools / "pip", f'#!/bin/sh\necho "pip $*" >> "{base}/pip.txt"\n')
        address = f"http://127.0.0.1:{server.server_port}"
        env = {k: v for k, v in os.environ.items() if not k.upper().endswith("_PROXY")}
        env |= {"PATH": f"{tools}{os.pathsep}{env['PATH']}", "OPENAI_API_KEY": "golden", "BASE_URL": f"{address}/base/v1",
                "OPENAI_BASE_URL": f"{address}/other/v1", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8"}
        options = {"--task": "Say hi.", "--name": "Hi", "--org": "Org", **case.get("options", {})}
        done = subprocess.run([PYTHON, "run.py", *[x for pair in options.items() for x in pair]], cwd=root, env=env,
                              input=case.get("stdin", ""), capture_output=True, encoding="utf-8", timeout=LIMIT)

        settings = [r.pop("settings") for r in seen if "settings" in r]

        def tidy(text):
            text = re.sub(r"(\*\*duration\*\*)=[\d.]+s", r"\1=<n>s", text.replace(str(base), "<base>"))
            return re.sub(r"(?<!\d)20\d{12}(?!\d)", "<time>", text)

        def marks(file):
            return (base / file).read_text() if (base / file).exists() else ""

        house = root / "WareHouse"
        logs = "\n".join(p.read_text(encoding="utf-8") for p in sorted(house.rglob("*Org*.log")))
        summary = logs.rpartition("Software Info: ")[2].split("ChatDev Starts")[0] if "**[Post Info]**" in logs else ""
        errors = [line for line in done.stderr.splitlines() if re.match(r"[\w.]+(Error|Exception)\b", line)]
        return {
            "case": name,
            "exit": done.returncode,
            "error": re.sub(r"0x[0-9a-f]+", "<at>", tidy(errors[-1])) if done.returncode and errors else None,
            "settings_of_the_requests": [s for i, s in enumerate(settings) if s not in settings[:i]],
            "requests": json.loads(json.dumps(seen).replace(address, "<service>")),
            "replies_not_asked_for": len(left),
            "warehouse": files_in(house, tidy),
            "summary": [line for line in tidy(summary).splitlines() if line],
            "cost_of_the_calls": round(sum(float(x) for x in re.findall(r"^cost: \$([\d.]+)$", logs, re.M)), 6),
            "said_test_pass": logs.count("Test Pass!"),
            "program_starts": len(marks("up/runs.txt")),
            "pip": marks("pip.txt").splitlines(),
            "left_outside_the_folder": sorted({p.name for p in root.iterdir()} - before - {"runs.txt"}),
        }
    finally:
        server.shutdown()
        server.server_close()
        shutil.rmtree(base, ignore_errors=True)


# ---- record and check ------------------------------------------------------------------------


def manifest():
    return "".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  expected/{p.name}\n" for p in sorted(EXPECTED.iterdir()))


def main(command="", *names):
    whole, names = not names, list(names) or list(CASES)
    if command not in ("record", "check"):
        print(__doc__)
        return 2
    with ThreadPoolExecutor(int(os.environ.get("CHATDEV_JOBS", "6"))) as pool:
        results = dict(zip(names, pool.map(run_case, names)))
    if command == "record":
        EXPECTED.mkdir(exist_ok=True)
        for name, result in results.items():
            (EXPECTED / f"{name}.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        (HERE / "MANIFEST.sha256").write_text(manifest())
        print(f"recorded {len(names)} cases")
        return 0
    different = []
    for name, result in results.items():
        file = EXPECTED / f"{name}.json"
        try:
            expected = json.loads(file.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            expected = {"unreadable": type(e).__name__}
        if result != expected:
            different.append(name)
            print("DIFF", name, sorted(k for k in result.keys() | expected.keys() if result.get(k) != expected.get(k)))
    if whole and {p.stem for p in EXPECTED.iterdir()} != set(CASES):
        print("the cases here are not the ones in expected/")
        return 1
    sealed = manifest() == (HERE / "MANIFEST.sha256").read_text()
    if not sealed:
        print("expected/ does not match MANIFEST.sha256 (fixtures were edited)")
    print(f"{len(names) - len(different)}/{len(names)} cases equal")
    return 0 if sealed and not different else 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
