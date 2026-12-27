"""Does the golden set see a broken conversion? One change at a time is made to a copy of it, and all
41 cases are run on the copy. The changes were written down and committed before the first run.

    python mutations.py [NAME ...]     # print who saw what; with no NAME, write results/mutations.json too
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
from pathlib import Path

from harness import HERE, JOBS, golden, run

#   name: (module of taskloop/, what is there, what is put in its place)
MUTANTS = {
    # the loop
    "result_not_stored": ("turn", 'x.results.add(task, result, f"result_{task[\'task_id\']}")', "pass"),
    "result_id_counts_turns": ("turn", 'f"result_{task[\'task_id\']}"', "f\"result_{x.state['done'] + 1}\""),
    "ranks_before_it_adds": ("turn", '"create": add_tasks, "rank": put_in_order', '"create": put_in_order, "rank": add_tasks'),
    "new_tasks_go_first": ("stores", "self.tasks.append(task)", "self.tasks.appendleft(task)"),
    "takes_the_last_task": ("stores", "self.tasks.popleft()", "self.tasks.pop()"),
    "ids_start_at_zero": ("stores", "deque(), 0", "deque(), -1"),
    "an_unread_ranking_empties_the_list": ("turn", "    if ranked:\n", "    if ranked is not None:\n"),
    "an_empty_list_is_not_ranked": ("turn", "(x.asked.check and len(names) < 2)", "not names"),
    "ranked_tasks_get_new_ids": ("turn", '{"task_id": number, "task_name": name} for', '{"task_id": x.tasks.next_task_id(), "task_name": name} for'),
    "shorter_wait_between_turns": ("turn", "time.sleep(5)", "time.sleep(4)"),
    # what is asked
    "four_results_as_context": ("turn", "top_results_num=5", "top_results_num=4"),
    "context_is_searched_by_task": ("turn", "query=objective", "query=task"),
    "creation_does_not_see_the_list": ("turn", "text, task, waiting)", "text, task, [])"),
    "one_word_of_a_prompt": ("prompts", "Do not remove any tasks.", "Do not remove tasks."),
    "trailing_newline_in_a_prompt": ("prompts", "with any other output.\"\"\"\n    return prompt", "with any other output.\n\"\"\"\n    return prompt"),
    "fixed_temperature": ("model", "temperature=s.temperature, max_tokens=max_tokens, n=1", "temperature=0.0, max_tokens=max_tokens, n=1"),
    "shorter_answers": ("model", "max_tokens: int = 2000) -> str", "max_tokens: int = 1000) -> str"),
    "larger_window": ("model", "WINDOW = 4000", "WINDOW = 4097"),
    # how a reply is read
    "a_bracket_ends_a_number": ("prompts", 'line.strip().split(".", 1)', 'line.strip().replace(")", ".", 1).split(".", 1)'),
    "names_keep_their_marks": ("prompts", 're.sub(r"[^\\w\\s_]+", "", parts[1]).strip()', "parts[1].strip()"),
    "a_new_task_needs_no_number": ("prompts", "(number or not numbered)", "True"),
    "a_ranked_task_needs_a_number": ("prompts", "(number or not numbered)", "number"),
    "reply_is_not_stripped": ("model", "message.content.strip()", "message.content"),
    # errors and ends
    "retry_after_five_seconds": ("model", "WAIT_S = 10", "WAIT_S = 5"),
    "an_invalid_request_ends_the_run": ("model", "if tries and (sent >= tries or isinstance(", "if (tries and sent >= tries or isinstance("),
    "gives_up_after_three": ("engine", "self._charge, self.asked.tries)", "self._charge, self.asked.tries or 3)"),
    "a_crash_ends_quietly": ("engine", "                raise self.raised from None\n", "                return\n"),
    "control_tokens_are_text": ("model", "() if self.plain else \"all\"", "()"),
    # what the conversion added
    "replies_are_checked_unasked": ("guard", "    check: bool = False", "    check: bool = True"),
    "state_is_kept_unasked": ("guard", "    keep: str | None = None", '    keep: str | None = "kept"'),
    "own_ids_unasked": ("guard", "    own_results: bool = False", "    own_results: bool = True"),
    "a_limit_unasked": ("guard", "    model_calls: int | None = None", "    model_calls: int | None = 12"),
}


@contextmanager
def broken(name):
    """The script of a copy of the app with the change NAME in it."""
    module, old, new = MUTANTS[name]
    with tempfile.TemporaryDirectory(prefix="babyagi-mutant-") as folder:
        app = Path(folder, "apps", "babyagi")
        shutil.copytree(HERE, app, ignore=shutil.ignore_patterns("__pycache__", "results"))
        Path(folder, "src").symlink_to(HERE.parents[1] / "src")
        source = app / "taskloop" / f"{module}.py"
        text = source.read_text()
        assert text.count(old) == 1, f"{name}: {old!r} is there {text.count(old)} times"
        source.write_text(text.replace(old, new))
        yield app / "babyagi.py"


def differs(asked) -> bool:
    case, script = asked
    return golden.text_of(run(golden.CASES[case], script)) != (golden.EXPECTED / f"{case}.json").read_text()


def main(argv):
    seen = {}
    with ProcessPoolExecutor(JOBS) as pool:
        for name in argv or MUTANTS:
            with broken(name) as script:
                seen[name] = [c for c, d in zip(golden.CASES, pool.map(differs, [(c, script) for c in golden.CASES])) if d]
            print(f"{len(seen[name]):3} of {len(golden.CASES)} cases differ  {name}  {', '.join(c.split('_')[0] for c in seen[name][:8])}", flush=True)
    missed = [n for n in seen if not seen[n]]
    print(f"{len(seen) - len(missed)} of {len(seen)} changes seen{'; missed: ' + ', '.join(missed) if missed else ''}")
    if not argv:
        (HERE / "results" / "mutations.json").write_text(json.dumps(seen, indent=1) + "\n")
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
