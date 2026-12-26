from utils import enumerate_resume, make_printv, write_jsonl
from executors import executor_factory
from parts import Item
from reflexion import write_and_grade
from generators import generator_factory, model_factory

from typing import List


def one_pass(work, turn):
    write_and_grade(work, turn, turn.ask("tester").answer)


def grade_again(work, turn):
    work.solved_at_the_end = work.grade(turn, work.code)


def run_immediate_refinement(
    dataset: List[dict],
    model_name: str,
    language: str,
    max_iters: int,
    pass_at_k: int,
    log_path: str,
    verbose: bool,
    is_leetcode: bool,
) -> None:
    exe = executor_factory(language)
    gen = generator_factory(language)
    model = model_factory(model_name)

    print_v = make_printv(verbose)

    num_items = len(dataset)
    num_success = 0
    for i, item in enumerate_resume(dataset, log_path):
        work = Item(item, gen, exe, model, one_pass, passes=pass_at_k, rounds=max_iters, reflect=False,
                    finish=grade_again).run()
        num_success += int(work.solved)

        item["is_solved"] = work.solved_at_the_end
        item["reflections"] = work.reflections
        item["solution"] = work.code
        write_jsonl(log_path, [item], append=True)

        print_v(
            f'completed {i+1}/{num_items}: acc = {round(num_success/(i+1), 2)}')
