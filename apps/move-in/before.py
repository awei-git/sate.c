"""Runs the old program: the SQL agent of LangChain (langchain-community 0.4.2, `create_sql_agent`), as it is installed,
with its own prompt, its own tools and its own defaults.

What is not theirs is here. `Asked` stands in for the model's client, so that the words come from the same small model by the
same road as the package's, and are paid for the same way. Their prompt is a text to be continued, and this client is a
chat with an assistant, which answers it by looking for tools of its own; so `CONTINUE` stands before it, and says
what a client that continues a text need not be told. One option is set, `handle_parsing_errors`, which lets the program go
on after a reply it cannot read; without it such a reply ends the run.
Needed for a live run only: a replay judges the calls and the answer that were recorded.
"""
import hashlib
import sqlite3
import warnings
from pathlib import Path

CONTINUE = """Below the line is a text that a program wrote and that you continue. Reply with what comes next in it and nothing else, in the \
format it describes, up to and including one Action Input, or the Final Answer. The program runs the action and comes back with the \
Observation. You have no tools of your own here, and need none.
----------
"""


def digest(file: Path) -> str:
    db = sqlite3.connect(file)
    try:
        return hashlib.sha256("\n".join(db.iterdump()).encode()).hexdigest()
    finally:
        db.close()


def run(question: str, shop: Path, folder: Path, ask) -> dict:
    """QUESTION asked of the program on its own copy of the database, which it may write to."""
    warnings.filterwarnings("ignore")
    from langchain_community.agent_toolkits.sql.base import create_sql_agent
    from langchain_community.utilities import SQLDatabase
    from langchain_core.callbacks import BaseCallbackHandler
    from langchain_core.language_models.llms import LLM

    file, calls = folder / "shop.sqlite", []
    db = sqlite3.connect(file)
    db.executescript(shop.read_text())
    db.close()

    class Asked(LLM):
        @property
        def _llm_type(self):
            return "asked"

        def _call(self, prompt, stop=None, run_manager=None, **_):
            text = ask(CONTINUE + prompt)
            for mark in stop or []:                        # an API stops there by itself
                text = text.split(mark)[0]
            return text

    class Overheard(BaseCallbackHandler):
        def on_tool_start(self, serialized, input_str, **_):
            calls.append({"tool": serialized["name"], "input": input_str, "output": "Error: broke off"})

        def on_tool_end(self, output, **_):
            calls[-1]["output"] = str(getattr(output, "content", output))

    as_made = digest(file)
    program = create_sql_agent(Asked(), db=SQLDatabase.from_uri(f"sqlite:///{file}"),
                               agent_executor_kwargs={"handle_parsing_errors": True})
    try:
        out = program.invoke({"input": question}, config={"callbacks": [Overheard()]})["output"]
        why = "" if not out.startswith("Agent stopped due to") else out
    except Exception as broke:                             # whatever ended it, there is no answer
        out, why = "", f"{type(broke).__name__}: {str(broke)[:300]}"
    calls = [c for c in calls if c["tool"].startswith("sql_db_")]
    return {"answer": "" if why else out, "why": why, "calls": calls, "changed": digest(file) != as_made}
