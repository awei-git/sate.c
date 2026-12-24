"""apps/tool-by-request: the recorded loop replays, a no is a no, and a tool that breaks the contract is not put to anyone."""
import shutil
import subprocess
import sys

from conftest import ROOT

APP = ROOT / "apps/tool-by-request"


def ran(*args, app=APP):
    return subprocess.run([sys.executable, str(app / "run.py"), *args], capture_output=True, text=True, timeout=300)


def test_a_missing_tool_is_built_tested_approved_and_used():
    done = ran()
    assert done.returncode == 0, done.stdout + done.stderr
    assert "passes 26 hidden tests" in done.stdout
    assert "6  The same task again: amount 84127.12, shipping 449.07, tax missing" in done.stdout


def test_a_tool_that_is_turned_down_does_not_get_in():
    done = ran("--answer", "reject")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "6  The same task again: amount not_computed" in done.stdout


def test_a_tool_that_breaks_the_contract_is_never_put_to_the_owner(tmp_path):
    (tmp_path / "src").symlink_to(ROOT / "src")
    app = shutil.copytree(APP, tmp_path / "apps/tool-by-request")
    tool = app / "results/built/tools/table_sum.py"
    text = tool.read_text()
    assert text.count("sum(v * 10 ** (scale - s) for v, s in values)") == 1
    tool.write_text(text.replace("sum(v * 10 ** (scale - s) for v, s in values)", "round(sum(v / 10 ** s for v, s in values)) * 10 ** scale"))
    done = ran(app=app)
    assert done.returncode == 1 and "no tool to ask about" in done.stderr, done.stdout + done.stderr
    assert "3  " not in done.stdout


def test_the_table_and_the_recorded_answers_hold_no_total_the_tool_did_not_work_out():
    assert "84127.12" not in (APP / "task/tables/spend.csv").read_text() + (APP / "results/built/tools/table_sum.py").read_text()


def test_a_total_the_tool_did_not_give_does_not_count(tmp_path):
    """Not called for the column, called and failed, or called and something else came back."""
    zero = tmp_path / "zero.py"
    zero.write_text("print('{\"rows\": 1, \"sum\": \"0\"}')\n")
    code = ("import run, sys; from pathlib import Path; from types import SimpleNamespace as N; from records import fingerprint; "
            "call = lambda column, exit, **more: {'name': run.TOOL, 'outcome': 'ok', 'exit': exit, "
            "'args': fingerprint({'path': 'tables/spend.csv', 'column': column, **more})}; "
            "ask = lambda calls, tool=run.RESULTS / 'built' / run.SCRIPT: "
            "run.not_from_the_tool(N(artifact=run.RIGHT, probe=N(tool_calls=calls)), tool); "
            "both = [call('amount', 0), call('shipping', 0, input='')]; "
            "print(ask([]), ask([call('amount', 0), call('shipping', 1)]), ask(both), ask(both, Path(sys.argv[1])))")
    done = subprocess.run([sys.executable, "-c", code, str(zero)], cwd=APP, capture_output=True, text=True, timeout=60)
    assert done.stdout.strip() == "['amount', 'shipping'] ['shipping'] [] ['amount', 'shipping']", done.stderr


def test_a_call_whose_price_nobody_knows_is_not_counted_as_free():
    code = ("import run; from types import SimpleNamespace as N; run.count_the_cost(); of = N(unpriced=0); "
            "[run.Runtime.priced(of, price) for price in (None, 0.5, 0)]; print(run.spent)")
    done = subprocess.run([sys.executable, "-c", code], cwd=APP, capture_output=True, text=True, timeout=60)
    assert done.stdout.strip() == "[None, 0.5, 0.0]", done.stderr
