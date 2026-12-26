from utils import enumerate_resume, make_printv, write_jsonl, resume_success_count
from executors import executor_factory
from parts import Item
from generators import generator_factory, model_factory

from typing import List


def write_and_grade(work, turn, tests):
    """Write until the tests pass or the rounds are spent, then ask for the hidden test."""
    passing, first = work.written(turn, tests)
    if first:
        # the first code: graded if it passes its own tests, and then there is no other pass, solved or not
        if passing:
            work.solved = work.grade(turn, work.code)
            work.over = True
    elif work.grade(turn, work.code):
        # reached with code that passes its tests, or with the last round
        work.item["solution"] = work.code
        work.solved = True


def run_reflexion(
    dataset: List[dict],
    model_name: str,
    language: str,
    max_iters: int,
    pass_at_k: int,
    log_path: str,
    verbose: bool,
    is_leetcode: bool = False
) -> None:
    def one_pass(work, turn):
        tests = work.item["visible_tests"] if is_leetcode else turn.ask("tester").answer
        write_and_grade(work, turn, tests)

    exe = executor_factory(language, is_leet=is_leetcode)
    gen = generator_factory(language)
    model = model_factory(model_name)

    print_v = make_printv(verbose)

    num_items = len(dataset)
    num_success = resume_success_count(dataset)
    for i, item in enumerate_resume(dataset, log_path):
        work = Item(item, gen, exe, model, one_pass, passes=pass_at_k, rounds=max_iters).run()
        num_success += int(work.solved)

        item["is_solved"] = work.solved
        item["reflections"] = work.reflections
        item["implementations"] = work.implementations
        item["test_feedback"] = work.test_feedback
        item["solution"] = work.code
        write_jsonl(log_path, [item], append=True)

        print_v(
            f'completed {i+1}/{num_items}: acc = {round(num_success/(i+1), 2)}')
