"""What a run is started with: the environment, the command line and the extra settings files,
read in upstream's order, and the lines upstream prints about them."""
from __future__ import annotations

import importlib
import os
from dataclasses import dataclass

PINK, RED, BLUE, YELLOW, GREEN = ("\033[%dm\033[1m" % n for n in (95, 91, 94, 93, 92))
OFF = "\033[0m\033[0m"
MODES = {"n": "alone", "none": "alone", "l": "local", "local": "local", "d": "distributed", "distributed": "distributed"}


def can_import(module_name: str) -> bool:
    try:
        importlib.import_module(module_name)
        return True
    except ImportError:
        return False


def needed(value, name: str):
    assert value, f"{RED}{name} environment variable is missing from .env{OFF}"


@dataclass
class Settings:
    model: str
    key: str
    store: str
    name: str
    objective: str
    first_task: str
    temperature: float
    mode: str = "none"
    joins: bool = False

    @property
    def human(self) -> bool:
        return self.model.startswith("human")

    @property
    def llama(self) -> bool:
        return self.model.startswith("llama")


def load() -> Settings:
    model = os.getenv("LLM_MODEL", os.getenv("OPENAI_API_MODEL", "gpt-3.5-turbo")).lower()
    key = os.getenv("OPENAI_API_KEY", "")
    if not model.startswith(("llama", "human")):
        needed(key, "OPENAI_API_KEY")
    store = os.getenv("RESULTS_STORE_NAME", os.getenv("TABLE_NAME", ""))
    needed(store, "RESULTS_STORE_NAME")
    s = Settings(model, key, store, os.getenv("INSTANCE_NAME", os.getenv("BABY_NAME", "BabyAGI")), os.getenv("OBJECTIVE", ""),
                 os.getenv("INITIAL_TASK", os.getenv("FIRST_TASK", "")), float(os.getenv("OPENAI_TEMPERATURE", 0.0)))
    files = os.getenv("DOTENV_EXTENSIONS", "").split(" ")
    if os.getenv("ENABLE_COMMAND_LINE_ARGS", "false").lower() == "true" and can_import("extensions.argparseext"):
        from extensions.argparseext import parse_arguments
        s.objective, s.first_task, s.model, files, s.name, s.mode, s.joins = parse_arguments()
    if files and can_import("extensions.dotenvext"):     # too late to set any of the above, as upstream has it
        from extensions.dotenvext import load_dotenv_extensions
        load_dotenv_extensions(files)
    return s


def announce(s: Settings, load_llama):
    """Upstream's opening lines. LOAD_LLAMA() brings in the local model, or says that it cannot."""
    print(f"{PINK}\n*****CONFIGURATION*****\n{OFF}")
    print(f"Name  : {s.name}")
    print(f"Mode  : {MODES.get(s.mode, 'undefined')}")
    print(f"LLM   : {s.model}")
    needed(s.objective, "OBJECTIVE")
    needed(s.first_task, "INITIAL_TASK")
    if s.llama and not load_llama():
        print(f"{RED}\nLlama LLM requires package llama-cpp. Falling back to GPT-3.5-turbo.{OFF}")
        s.model = "gpt-3.5-turbo"
    if s.model.startswith("gpt-4"):
        print(f"{RED}\n*****USING GPT-4. POTENTIALLY EXPENSIVE. MONITOR YOUR COSTS*****{OFF}")
    if s.human:
        print(f"{RED}\n*****USING HUMAN INPUT*****{OFF}")
    print(f"{BLUE}\n*****OBJECTIVE*****\n{OFF}")
    print(f"{s.objective}")
    if not s.joins:
        print(f"{YELLOW}\nInitial task:{OFF} {s.first_task}")
    else:
        print(f"{YELLOW}\nJoining to help the objective{OFF}")
