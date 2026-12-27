"""The log of a run, and the summary that is read back out of it.

The log keeps upstream's format line for line: its replay page and its summary both read it.
The texts are ChatDev's (Apache-2.0, ../upstream/LICENSE).
"""
from __future__ import annotations

import html
import logging
import os
import re
import time

import markdown


def now() -> str:
    return time.strftime("%Y%m%d%H%M%S", time.localtime())


def say(role: str, content: str = "") -> None:
    line = f"{role}: {content}\n" if content else f"{role}\n"
    print(line)
    logging.info(line)


def table(name: str, rows: dict) -> None:
    """What a talk was opened with, one row for each value."""
    say("System", f"**[{name}]**\n\n| Parameter | Value |\n| --- | --- |\n"
                  + "\n".join(f"| **{key}** | {_plain(value)} |" for key, value in rows.items()))


def _plain(value) -> str:
    return re.sub(r"<[^>]*>", "", markdown.markdown(html.unescape(str(value)))).replace("\n", " ")


def summary(folder: str, log: str, model) -> str:
    """The figures at the end of a run. The cost is what upstream reports, which for its default model is not what
    the calls cost: MODEL.summed holds the prices it adds up with."""
    print("dir:", folder)
    names = os.listdir(folder)
    code = [n for n in names if n.endswith(".py")]
    pictures = [n for n in names if n.endswith(".png")]
    documents = [n for n in names if not n.endswith((".py", ".png")) and os.path.isfile(os.path.join(folder, n))]

    def text(name):
        with open(name, encoding="utf8") as file:
            return file.read().split("\n")

    def filled(name):
        return len([line for line in text(os.path.join(folder, name)) if line.strip()])

    version = -1
    if "meta.txt" in names:
        meta = text(os.path.join(folder, "meta.txt"))
        version = float([meta[i + 1] for i, line in enumerate(meta) if "Code_Version" in line][0]) + 1
    lines = text(log)

    def tokens(kind):
        found = [int(line.split(": ")[-1]) for line in lines if line.startswith(f"{kind}_tokens:")]
        return sum(found) if found else -1

    asked, answered = tokens("prompt"), tokens("completion")
    figures = {
        "💰**cost**": "${:.6f}".format(len(pictures) * 0.016 + asked * model.summed[0] / 1000 + answered * model.summed[1] / 1000),
        "🔨**version_updates**": version,
        "📃**num_code_files**": len(code),
        "🏞**num_png_files**": len(pictures),
        "📚**num_doc_files**": len(documents),
        "📃**code_lines**": sum(filled(n) for n in code),
        "📋**env_lines**": filled("requirements.txt") if "requirements.txt" in names else -1,
        "📒**manual_lines**": filled("manual.md") if "manual.md" in names else -1,
        "🗣**num_utterances**": sum("**[Start Chat]**" in line for line in lines) + sum("<->" in line for line in lines),
        "🤔**num_self_reflections**": sum("on : Reflection" in line for line in lines),
        "❓**num_prompt_tokens**": asked,
        "❗**num_completion_tokens**": answered,
        "🌟**num_total_tokens**": tokens("total")}
    return "".join(f"\n\n{name}={value}" for name, value in figures.items())
