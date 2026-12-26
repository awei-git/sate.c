from utils import enumerate_resume, make_printv, write_jsonl
from executors import executor_factory
from parts import Item
from generators import generator_factory, model_factory

from typing import List

SIMPLE_COMPLETION_INSTRUCTION = "# Write the body of this function only."
SIMPLE_CHAT_INSTRUCTION = "You are a programming assistant. You will be given a function signature and docstring. You should fill in the following text of the missing function body. For example, the first line of the completion should have 4 spaces for the indendation so that it fits syntactically with the preceding signature."


def one_pass(work, turn):
    work.written(turn, None)
    work.solved = work.grade(turn, work.code)


def run_simple(
        dataset: List[dict],
        model_name: str,
        language: str,
        pass_at_k: int,
        log_path: str,
        verbose: bool,
        is_leetcode: bool = False
    ) -> None:
    exe = executor_factory(language, is_leet=is_leetcode)
    gen = generator_factory(language)
    model = model_factory(model_name)

    print_v = make_printv(verbose)
    
    num_items = len(dataset)
    num_success = 0
    for i, item in enumerate_resume(dataset, log_path):
        work = Item(item, gen, exe, model, one_pass, passes=pass_at_k,
                    hidden={"timeout": 20 if is_leetcode else 10}).run()
        num_success += int(work.solved)
        item["solution"] = work.code
        
        item["is_solved"] = work.solved
        write_jsonl(log_path, [item], append=True)

        print_v(f'completed {i+1}/{num_items}: acc = {round(num_success/(i+1), 2)}')
