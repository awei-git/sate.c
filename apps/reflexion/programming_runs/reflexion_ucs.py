import warnings
from lazzzy.ucs import ucs
from utils import enumerate_resume, write_jsonl
from executors import executor_factory
from parts import Item, Part
from generators import generator_factory, model_factory

from typing import List, Set, Tuple


DEBUG = True


def debug_print(*args):
    if DEBUG:
        print(*args, flush=True)


class State:
    def __init__(self, code: str, feedback: str, reflection: str, state: Tuple[bool]):
        self.code = code
        self.feedback = feedback
        self.reflection = reflection
        self.state = state

    def __repr__(self):
        return f"State(code={self.code}, feedback={self.feedback}, reflection={self.reflection}, state={self.state})"

    def is_goal(self):
        return all(self.state)

    def __hash__(self):
        return hash((self.code, self.feedback, self.reflection))

    def get_unique_id(self):
        res = 0
        for i in range(len(self.state)):
            res += self.state[i] * (2**i)

        return res


def run_reflexion_ucs(
    dataset: List[dict],
    model_name: str,
    language: str,
    max_iters: int,
    pass_at_k: int,
    log_path: str,
    verbose: bool,
    expansion_factor: int,
    is_leetcode: bool = False
) -> None:
    def branch(work, turn):
        new_funcs = gen.func_impl(
            func_sig=work.item["prompt"],
            model=work.model,
            strategy="reflexion",
            num_comps=expansion_factor,
            temperature=0.75,
            **turn.given
        )
        assert isinstance(new_funcs, list)
        return new_funcs

    def one_pass(work, turn):
        debug_print(f"item {work.number} pass {turn.attempt - 1}")
        tests_i = turn.ask("tester").answer
        if len(tests_i) == 0:
            warnings.warn(f"no internal tests generated for item {work.number}")

        # first attempt
        debug_print("first attempt")
        is_passing, _ = work.written(turn, tests_i)
        work.first = work.code
        feedback = work.test_feedback[-1]
        debug_print(f"first attempt: \n{work.code}\n{feedback}\n{work.state}")

        # if solved, exit--pass_at_k 1 early
        if is_passing:
            debug_print("solved at first attempt")
            work.solved = work.grade(turn, work.code)
            work.over = True
            return

        state = work.state
        reflection = turn.ask("reflector", code=work.code, feedback=feedback).answer
        start = State(work.code, feedback, reflection, state)

        # The search is this part's own code: the engine knows attempts one after another, each from the
        # one before, and not a set of codes of which the best is gone on from
        def expand(state: State) -> Set[Tuple[State, float]]:
            new_states: Set[Tuple[State, float]] = set()

            debug_print(f"start expansion of: {state.state}")
            new_funcs = turn.ask("brancher", prev_func_impl=state.code, feedback=state.feedback,
                                 self_reflection=state.reflection).answer
            debug_print(f"generated num of funcs: {len(new_funcs)}")

            already_seen = set()

            for new_func in new_funcs:
                if new_func in already_seen:
                    debug_print(f"skipping a func because already seen.")
                    continue

                already_seen.add(new_func)

                is_passing = turn.ask("runner", code=new_func, tests=tests_i).ok
                feedback, new_state = work.test_feedback[-1], work.state
                debug_print(
                    f"expanding: \n{new_func}\n{feedback}\n{new_state}")

                if is_passing:
                    # return immediately if solved
                    return set([(State(new_func, feedback, "", new_state), 0)])

                new_reflection = turn.ask("reflector", code=new_func, feedback=feedback).answer

                num_failing = len([x for x in new_state if not x])
                new_states.add(
                    (State(new_func, feedback, new_reflection, new_state), num_failing))

            debug_print(f"returning new states: {new_states}")

            return new_states

        def when_none(l: List[State]) -> State:
            debug_print(f"when_none called on: {l}")
            return min(l, key=lambda x: len([y for y in x.state if not y]))

        # this is either the goal state, or if not found, the current best state (lowest failed tests)
        best = ucs(
            start=start,
            expand=expand,
            is_goal=lambda x: x.is_goal(),
            # NOTE: this way we reduce our search space significantly
            # the maximum number of nodes is 2^num_tests,
            # which is 2^5 = 32
            get_unique_id=lambda x: x.get_unique_id(),
            when_none=when_none
        )
        assert best is not None  # impossible due to our when_none

        debug_print("BEST CODE:\n\n\n")
        debug_print(best.code)
        if work.grade(turn, best.code):
            work.item["solution"] = best.code
            work.solved = True

    exe = executor_factory(language, is_leet=is_leetcode)
    gen = generator_factory(language)
    model = model_factory(model_name)

    num_items = len(dataset)
    num_success = 0
    for i, item in enumerate_resume(dataset, log_path):
        work = Item(item, gen, exe, model, one_pass, passes=pass_at_k, hidden={"timeout": 5}, more=(
            Part("brancher", "several codes at once, from one that failed", lambda turn: branch(work, turn)),))
        work.first = ""
        work.number = i
        work.run()
        num_success += int(work.solved)

        item["is_solved"] = work.solved
        item["reflections"] = work.reflections
        item["solution"] = work.first
        write_jsonl(log_path, [item], append=True)

        if verbose:
            print(
                f'completed {i+1}/{num_items}: acc = {round(num_success/(i+1), 2)}')
