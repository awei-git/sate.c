from utils import enumerate_resume, write_jsonl, make_printv
from executors import executor_factory
from parts import Item
from generators import generator_factory

from typing import List


def run_test_acc(
    dataset: List[dict],
    model: str,
    language: str,
    pass_at_k: int,
    log_path: str,
    verbose: bool,
    is_leetcode: bool = False
) -> None:
    def one_pass(work, turn):
        work.tests = turn.ask("tester").answer
        print_v(work.tests)

        code = work.item["prompt"] + work.item["canonical_solution"]
        print_v(code, flush=True)
        work.solved = turn.ask("runner", code=code, tests=work.tests).ok

    exe = executor_factory(language, is_leet=is_leetcode)
    gen = generator_factory(language)

    print_v = make_printv(verbose)

    num_items = len(dataset)
    num_success = 0
    for i, item in enumerate_resume(dataset, log_path):
        work = Item(item, gen, exe, model, one_pass, passes=pass_at_k)
        work.tests = []
        work.run()
        num_success += int(work.solved)
        item["solution"] = work.tests

        item["is_solved"] = work.solved
        write_jsonl(log_path, [item], append=True)

        print_v(
            f'completed {i+1}/{num_items}: acc = {round(num_success/(i+1), 2)}')
