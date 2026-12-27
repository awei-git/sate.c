"""What the company does outside its own text: start the program, install a package, order a picture."""
from __future__ import annotations

import os
import re
import signal
import subprocess
import time

import openai
import requests

from .log import say

FINE = "The software run successfully without errors."
MISSING = re.compile(r"No module named '(\S+)'")


def start(folder: str) -> tuple:
    """(whether there is a bug, the report). Upstream's test: three seconds, and only a traceback counts."""
    process = subprocess.Popen(f"cd {folder}; ls -l; python3 main.py;", shell=True, preexec_fn=os.setsid,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        time.sleep(3)
        if process.poll() is None:
            os.killpg(os.getpgid(process.pid), signal.SIGTERM)
        errors = process.stderr.read().decode("utf-8")
    except Exception as failure:
        return True, f"An error occurred: {failure}"
    return (True, errors.replace(folder + "/", "")) if "traceback" in errors.lower() else (False, FINE)


def install(module: str) -> None:
    subprocess.Popen(f"pip install {module}", shell=True).wait()
    installed(module)


def installed(module: str) -> None:
    say(f"**[CMD Execute]**\n\n[CMD] pip install {module}")


def picture(wanted: str) -> bytes:
    """Ordered from the image service of the library's own settings, not from BASE_URL."""
    ordered = openai.images.generate(prompt=wanted, n=1, size="256x256")
    return requests.get(ordered.data[0].url).content


def listen() -> str:
    """What the person at the terminal has to say: lines up to `end`, or `exit`."""
    lines = []
    while True:
        line = input(">>>>>>")
        if line.strip().lower() == "end":
            return "\n".join(lines)
        if line.strip().lower() == "exit":
            return "exit"
        lines.append(line)
