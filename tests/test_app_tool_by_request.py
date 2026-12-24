"""apps/tool-by-request: the recorded loop replays, a no is a no, and a tool that breaks the contract is not put to anyone."""
import json
import shutil
import subprocess
import sys

import pytest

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


def test_a_total_the_tool_did_not_give_does_not_count():
    """Not called for the column, called and failed, or called and something else came back."""
    code = ("import run; "
            "call = lambda column, total, exit=0, **more: ({'path': 'tables/spend.csv', 'column': column, **more}, "
            "{'exit': exit, 'stdout': run.json.dumps({'rows': 1, 'sum': total})}); "
            "ask = lambda *calls: run.not_from_the_tool(run.RIGHT, calls); amount, shipping = '84127.12', '449.07'; "
            "print(ask(), ask(call('amount', amount), call('shipping', shipping, 1)), "
            "ask(call('amount', '0'), call('shipping', shipping)), ask(call('amount', shipping), call('shipping', amount)), "
            "ask(call('amount', amount), call('shipping', shipping, input='')), "
            "[run.not_from_the_tool(run.RIGHT, [({'path': 'tables/spend.csv', 'column': 'amount'}, {'exit': 0, 'stdout': said})]) for said in ('no json', '[]')])")
    done = subprocess.run([sys.executable, "-c", code], cwd=APP, capture_output=True, text=True, timeout=60)
    assert done.stdout.strip() == "['amount', 'shipping'] ['shipping'] ['amount'] ['amount', 'shipping'] [] " \
        "[['amount', 'shipping'], ['amount', 'shipping']]", done.stderr


def test_a_call_whose_price_nobody_knows_is_not_counted_as_free():
    code = ("import run; from types import SimpleNamespace as N; run.count_the_cost(); of = N(unpriced=0); "
            "[run.Runtime.priced(of, price) for price in (None, 0.5, 0)]; print(run.spent)")
    done = subprocess.run([sys.executable, "-c", code], cwd=APP, capture_output=True, text=True, timeout=60)
    assert done.stdout.strip() == "[None, 0.5, 0.0]", done.stderr


# -- round two

KINDS = ("working-days", "percentile", "two-ledgers", "version-range")


def second(app=APP):
    return subprocess.run([sys.executable, str(app / "round2/round2.py")], capture_output=True, text=True, timeout=600)


def test_every_recorded_run_of_round_two_counts_again():
    done = second()
    assert done.returncode == 0, done.stdout + done.stderr
    assert "12 of 12 runs got their tool and then answered right; the bar was 10." in done.stdout


def test_a_tool_of_round_two_that_was_changed_does_not_get_in_again(tmp_path):
    (tmp_path / "src").symlink_to(ROOT / "src")
    app = shutil.copytree(APP, tmp_path / "apps/tool-by-request")
    for record in (app / "round2/results").glob("*.json"):
        if record.name != "percentile-1.json":
            record.unlink()
    script, = (app / "round2/results/percentile-1/tools").glob("*.py")
    script.write_text('print(\'{"count": 227, "skipped": 13, "value": "2170"}\')\n')      # it knows the one answer
    done = second(app)
    assert done.returncode == 1 and "percentile 1: no tool to ask about" in done.stdout, done.stdout + done.stderr


@pytest.mark.parametrize("change, said", [
    (lambda r: r["first"].update(answer=r["second"]["answer"]), "the recorded first answer was already right"),
    (lambda r: r["second"].update(answer=None), "the recorded second answer is not right"),
    (lambda r: [c.update(exit=1) for c in r["calls"]], "no recorded call of the tool printed the right answer")])
def test_a_record_that_does_not_hold_the_rule_does_not_count_again(tmp_path, change, said):
    (tmp_path / "src").symlink_to(ROOT / "src")
    app = shutil.copytree(APP, tmp_path / "apps/tool-by-request")
    for file in (app / "round2/results").glob("*.json"):
        if file.name != "percentile-1.json":
            file.unlink()
    file = app / "round2/results/percentile-1.json"
    record = json.loads(file.read_text())
    change(record)
    file.write_text(json.dumps(record))
    done = second(app)
    assert done.returncode == 1 and f"percentile 1: {said}" in done.stdout, done.stdout + done.stderr


def test_the_hidden_tests_and_the_right_answers_are_what_the_reference_gives(tmp_path):
    """And no right answer is in anything an agent is shown."""
    contract = {"__name__": "contract"}
    exec((APP / "round2/packages/tool-builder/oracles/contract.py").read_text(), contract)
    for kind in KINDS:
        at = APP / "round2/kinds" / kind
        task = json.loads((at / "task.json").read_text())
        world = shutil.copytree(at / "task", tmp_path / kind)
        contract["ENTRY"] = {"timeout_s": 60}
        contract["TESTS"] = [*json.loads((at / "tests.json").read_text()), {
            "id": "the question", "args": list(task["args"].values()), "prints": task["right"],
            "files": {str(f.relative_to(world)): f.read_bytes().decode() for f in world.rglob("*") if f.is_file()}}]
        assert len(contract["TESTS"]) > 30 and contract["check"](at / "reference.py") == [], kind
        shown = (at / "contract.md").read_text() + "".join(contract["TESTS"][-1]["files"].values())
        assert json.dumps(task["right"]) not in shown, kind
