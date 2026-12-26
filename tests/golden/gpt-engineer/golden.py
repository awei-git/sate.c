"""Golden set for gpt-engineer @ a90fcd5, cut to gpt_engineer/core/: scripted-model replay fixtures.

Each case drives upstream's real `SimpleAgent` / steps with a scripted model. The scripted
model replaces only the network call (`AI.backoff_inference`); message building, collapsing,
token accounting, parsing, diff validation, retries and disk memory are upstream code.
Recorded per case: the messages sent to the model at each call, the files returned, the
memory log files written (timestamps stripped), the number of model calls, and any exception.

    python golden.py record
    python golden.py check
    GPTE_IMPL=my_pkg python golden.py check    # a converted package with the same core/ layout

Cases D01-D09 replay upstream's own improve fixtures (tests/core/improve_function_test_cases),
whose upstream tests mostly assert only "does not crash"; here their outputs are frozen too.
Run with the working directory at the upstream checkout root (the fixtures are read from it),
or set GPTE_ROOT. Model responses are scripted, not captured from a live model.
"""

import hashlib
import importlib
import io
import json
import os
import re
import sys
import tempfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
EXPECTED = HERE / "expected"
PKG = os.environ.get("GPTE_IMPL", "gpt_engineer")
ROOT = Path(os.environ.get("GPTE_ROOT", "."))


def mod(name):
    return importlib.import_module(f"{PKG}.{name}")


AI = mod("core.ai").AI
SimpleAgent = mod("core.default.simple_agent").SimpleAgent
steps = mod("core.default.steps")
FilesDict = mod("core.files_dict").FilesDict
Prompt = mod("core.prompt").Prompt
DiskExecutionEnv = mod("core.default.disk_execution_env").DiskExecutionEnv
from langchain_core.messages import AIMessage  # noqa: E402  (upstream's message type)


class ScriptedAI(AI):
    """Upstream AI with the network call replaced. Skips __init__ so no key or client is needed."""

    def __init__(self, script, model_name="gpt-4o", vision=False):
        self.temperature, self.azure_endpoint, self.streaming = 0.1, None, False
        self.model_name, self.vision = model_name, vision
        self.llm = None
        self.token_usage_log = mod("core.token_usage").TokenUsageLog(model_name)
        self.script = list(script)
        self.calls = []

    def backoff_inference(self, messages):
        self.calls.append([{"type": m.type, "content": clip(m.content)} for m in messages])
        if not self.script:
            raise RuntimeError("scripted model exhausted")
        return AIMessage(content=self.script.pop(0))


def clip(content, limit=600):
    """Long prompt bodies are frozen by hash so the fixtures stay reviewable."""
    text = content if isinstance(content, str) else json.dumps(content, sort_keys=True)
    if len(text) <= limit:
        return content
    return {"sha256": hashlib.sha256(text.encode()).hexdigest(), "chars": len(text),
            "head": text[:200], "tail": text[-200:]}


TS = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d+$", re.M)


def digest(files):
    return {k: {"sha256": hashlib.sha256(v.encode()).hexdigest(), "lines": v.count("\n") + 1}
            for k, v in sorted(dict(files).items())}


def memory_logs(base):
    logs = Path(base) / ".gpteng" / "memory" / "logs"
    if not logs.is_dir():
        return {}
    return {str(p.relative_to(logs)): TS.sub("<ts>", p.read_text())
            for p in sorted(logs.rglob("*")) if p.is_file()}


def tokens(ai):
    return [{"step": t.step_name, "in": t.in_step_prompt_tokens, "out": t.in_step_completion_tokens}
            for t in ai.token_usage_log.log()]


def fixture(name):
    return (ROOT / "tests" / "core" / "improve_function_test_cases" / name).read_text()


CODE = ("hello.py\n```python\nprint('hi')\n```\n\nutil/__init__.py\n```\n```\n\n"
        "requirements.txt\n```\n# none\n```\n")
RUN_SH = "```bash\npython3 hello.py\n```"
MAIN = {"main.py": "def f():\n    return 1\n\nprint(f())\n"}
GOOD_DIFF = "```diff\n--- main.py\n+++ main.py\n@@ -1,2 +1,2 @@\n def f():\n-    return 1\n+    return 2\n```"
BAD_DIFF = "```diff\n--- main.py\n+++ main.py\n@@ -1,2 +1,2 @@\n def g():\n-    return 9\n+    return 2\n```"
NEW_FILE = "```diff\n--- /dev/null\n+++ extra.py\n@@ -0,0 +1,2 @@\n+X = 1\n+Y = 2\n```"

# (kind, args, script) ; kind: init | improve | execute
CASES = {
    "G01_init_files_and_entrypoint": ("init", {"prompt": "write hello"}, [CODE, RUN_SH]),
    "G02_init_custom_entrypoint_prompt_two_blocks": (
        "init", {"prompt": "write hello", "entrypoint_prompt": "Just run it."},
        [CODE, "```sh\npip install x\n```\nthen\n```sh\npython3 hello.py\n```"]),
    "G03_init_no_files_in_reply": ("init", {"prompt": "nothing"}, ["I cannot do that.", "no script"]),
    "G04_improve_valid_diff": ("improve", {"files": MAIN, "prompt": "return 2"}, [GOOD_DIFF]),
    "G05_improve_new_file": ("improve", {"files": MAIN, "prompt": "add extra"}, [NEW_FILE]),
    "G06_improve_bad_then_fixed": ("improve", {"files": MAIN, "prompt": "return 2"}, [BAD_DIFF, GOOD_DIFF]),
    "G07_improve_bad_until_retry_cap": ("improve", {"files": MAIN, "prompt": "return 2"}, [BAD_DIFF] * 6),
    "G08_improve_reply_without_diff": ("improve", {"files": MAIN, "prompt": "?"}, ["No change needed."]),
    "G09_execute_declined": ("execute", {"answer": "n", "run_sh": "echo ran > ran.txt\n"}, []),
    "G10_execute_accepted_runs_unconfined": (
        "execute", {"answer": "y", "run_sh": "echo ran > ran.txt\nmkdir -p ../outside && echo x > ../outside/mark\n"},
        []),
    "G11_execute_missing_entrypoint": ("execute", {"answer": "y", "run_sh": None}, []),
}
DIFF_FIXTURES = {  # upstream tests/core/test_salvage_correct_hunks.py, same file names
    "D01_task_master": ("taskmaster.py", "task_master"),
    "D02_wheaties_long": ("VMClonetest.ps1", "wheaties_example"),
    "D03_vgvishesh_wrong_diff": ("src/components/SocialLinks.tsx", "vgvishesh_example"),
    "D04_vgvishesh_non_change": ("src/App.tsx", "vgvishesh_example_2"),
    "D05_apps_benchmark_6": ("main.py", "apps_benchmark_6"),
    "D06_apps_benchmark_6_v2": ("main.py", "apps_benchmark_6_v2"),
    "D07_create_two_new_files": ("main.py", "create_two_new_files"),
    "D08_theo_case": ("dockerfile", "theo_case"),
    "D09_zbf_yml_missing": ("src/main/resources/application.yml", "zbf_yml_missing"),
}


def run_case(name):
    out = {"case": name}
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp) / "proj"
        base.mkdir()
        if name in DIFF_FIXTURES:
            fname, stem = DIFF_FIXTURES[name]
            kind, args = "improve", {"files": {fname: fixture(f"{stem}_code")}, "prompt": "apply"}
            script = [fixture(f"{stem}_chat")] * 6   # the same reply on every retry
        else:
            kind, args, script = CASES[name]
        ai = ScriptedAI(script)
        agent = SimpleAgent.with_default_config(str(base), ai)
        buf = io.StringIO()
        try:
            with redirect_stdout(buf):
                if kind == "init":
                    files = agent.init(Prompt(args["prompt"], entrypoint_prompt=args.get("entrypoint_prompt", "")))
                elif kind == "improve":
                    files = agent.improve(FilesDict(args["files"]), Prompt(args["prompt"]))
                else:
                    work = base / "work"
                    files = FilesDict({"main.py": "print(1)\n"})
                    if args["run_sh"] is not None:
                        files["run.sh"] = args["run_sh"]
                    with mock.patch("builtins.input", return_value=args["answer"]):
                        files = steps.execute_entrypoint(ai, DiskExecutionEnv(str(work)), files)
                    out["after_run_workdir"] = sorted(
                        str(p.relative_to(base)) for p in base.rglob("*") if p.is_file()
                        and ".gpteng" not in p.parts)
            out["files"] = digest(files)
        except Exception as e:
            out["exception"] = {"type": type(e).__name__, "message": str(e).replace(tmp, "<tmp>")}
        out["model_calls"] = ai.calls
        out["n_model_calls"] = len(ai.calls)
        out["unused_script_steps"] = len(ai.script)
        out["tokens"] = tokens(ai)
        out["memory_logs"] = {k: clip(v.replace(tmp, "<tmp>"), 2000)
                              for k, v in memory_logs(base).items()}
        out["stdout_has_confirm_prompt"] = "Do you want to execute this code?" in buf.getvalue()
    return json.loads(json.dumps(out, default=str))


def all_results():
    return {n: run_case(n) for n in [*CASES, *DIFF_FIXTURES]}


def manifest():
    return "".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  expected/{p.name}\n"
                   for p in sorted(EXPECTED.glob("*.json")))


def main(cmd):
    n = len(CASES) + len(DIFF_FIXTURES)
    if cmd == "record":
        EXPECTED.mkdir(exist_ok=True)
        for k, r in all_results().items():
            (EXPECTED / f"{k}.json").write_text(json.dumps(r, indent=2, ensure_ascii=False) + "\n")
        (HERE / "MANIFEST.sha256").write_text(manifest())
        print(f"recorded {n} cases")
        return 0
    if cmd == "check":
        bad = [k for k, r in all_results().items()
               if r != json.loads((EXPECTED / f"{k}.json").read_text())]
        for b in bad:
            print("DIFF", b)
        sealed = manifest() == (HERE / "MANIFEST.sha256").read_text()
        if not sealed:
            print("expected/ does not match MANIFEST.sha256 (fixtures were edited)")
        print(f"{n - len(bad)}/{n} cases equal")
        return 0 if not bad and sealed else 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else ""))
