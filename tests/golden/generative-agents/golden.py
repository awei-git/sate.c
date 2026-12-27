"""Golden set for the Generative Agents archaeology (docs/stage2/generative-agents-archaeology.md).

Method: characterization tests. Upstream runs unmodified at a pinned commit with a
scripted model in place of the OpenAI client, and what it does is recorded. A later
conversion must produce the same records.

    GA_ROOT=<checkout of generative_agents at PIN> python golden.py record
    GA_ROOT=<checkout>                             python golden.py check
    GA_ROOT=<checkout> GA_IMPL=<backend dir>       python golden.py check

GA_IMPL is a directory laid out like upstream's reverie/backend_server; it defaults to
upstream's own. The map and the seed simulation always come from GA_ROOT. Nothing is
written into either: simulations are forked into a temporary directory.

What is replaced, all of it outside upstream's files: the `openai` module (scripted
replies, embeddings hashed from the words), `selenium` (imported, never used by the
server), `utils` (upstream leaves it out of the repository and tells the user to write
it), `time.sleep`, the browser (the next environment file is written from the last
movement file), and the random seed. No network is used.

Requests to the model contain upstream's prompt text, so a record keeps the name of the
prompt file, the length and a hash, never the text.

Needs numpy. Recorded with the interpreter upstream names, Python 3.9.
"""
import builtins
import collections
import contextlib
import datetime
import hashlib
import io
import json
import math
import os
import random
import re
import shutil
import sys
import tempfile
import time
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXPECTED = HERE / "expected"
MANIFEST = HERE / "MANIFEST.sha256"
PIN = "fe05a71d3e4ed7d10bf68aa4eda6dd995ec070f4"
BASE = "base_the_ville_isabella_maria_klaus"
ISABELLA, MARIA, KLAUS = "Isabella Rodriguez", "Maria Lopez", "Klaus Mueller"
NAMES = [ISABELLA, MARIA, KLAUS]
CAFE = "the Ville:Hobbs Cafe:cafe"
DAY = 8640  # steps of 10 seconds

CASES = {}


def case(fn):
    CASES[fn.__name__] = fn
    return fn


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# --- the scripted model ------------------------------------------------------------

PROMPTS = {  # prompt file -> short name used in the records
    "v2/wake_up_hour_v1": "wake_up_hour",
    "v2/daily_planning_v6": "daily_plan",
    "v2/generate_hourly_schedule_v2": "hourly_schedule",
    "v2/task_decomp_v3": "task_decomp",
    "v1/action_location_sector_v1": "action_sector",
    "v1/action_location_object_vMar11": "action_arena",
    "v1/action_object_v2": "action_object",
    "v3_ChatGPT/generate_pronunciatio_v1": "emoji",
    "v2/generate_event_triple_v1": "event_triple",
    "v3_ChatGPT/generate_obj_event_v1": "object_state",
    "v2/new_decomp_schedule_v1": "revise_schedule",
    "v2/decide_to_talk_v2": "decide_to_talk",
    "v2/decide_to_react_v1": "decide_to_react",
    "v3_ChatGPT/summarize_conversation_v1": "summarize_conversation",
    "v3_ChatGPT/poignancy_event_v1": "poignancy_event",
    "v3_ChatGPT/poignancy_chat_v1": "poignancy_chat",
    "v3_ChatGPT/generate_focal_pt_v1": "focal_points",
    "v2/generate_focal_pt_v1": "focal_points_fallback",
    "v2/insight_and_evidence_v1": "insights",
    "v3_ChatGPT/summarize_chat_relationship_v2": "relationship",
    "v3_ChatGPT/iterative_convo_v1": "next_utterance",
    "v2/planning_thought_on_convo_v1": "planning_after_chat",
    "v3_ChatGPT/memo_on_convo_v1": "memo_after_chat",
    "v2/memo_on_convo_v1": "memo_after_chat_fallback",
    "v2/whisper_inner_thought_v1": "whisper",
}

HOURS = {  # wake-up hour, then (first hour, activity) in order
    ISABELLA: (6, [(6, "getting ready for the day"), (8, "opening the cafe"),
                   (9, "serving customers at the cafe"), (13, "inviting guests to the party"),
                   (15, "serving customers at the cafe"), (20, "reading at home"),
                   (22, "sleeping")]),
    MARIA: (7, [(7, "getting ready for the day"), (9, "studying physics at the cafe"),
                (12, "having lunch at the cafe"), (13, "studying physics at the library"),
                (17, "having dinner at the cafe"), (18, "streaming games at home"),
                (22, "sleeping")]),
    KLAUS: (7, [(7, "getting ready for the day"), (8, "writing a paper at the library"),
                (12, "having lunch at the cafe"), (13, "writing a paper at the library"),
                (17, "having dinner at the cafe"), (18, "reading at home"),
                (22, "sleeping")]),
}
PLACES = [  # word in the activity -> sector, arena, object
    ("cafe", "Hobbs Cafe", "cafe", "cafe customer seating"),
    ("party", "Hobbs Cafe", "cafe", "behind the cafe counter"),
    ("library", "Oak Hill College", "library", "library table"),
]
SUBTASKS = ["setting up", "working through the main part", "taking a short break",
            "finishing up"]


def split_words(text):
    return re.findall(r"[a-z0-9]+", text.lower())


class Script:
    """Replies in the format each upstream parser asks for."""

    def topic(self, a):
        """The party, once the text put in front of the model mentions it: news has to travel."""
        return "party" if "party" in " ".join(a.values()) else "day"

    def wake_up_hour(self, a):
        return " %dam" % HOURS[self.person(a[2])][0]

    def daily_plan(self, a):
        blocks = [b for b in HOURS[self.person(a[3])][1][1:] if b[1] != "sleeping"]
        return " " + " ".join("%s at %d:00, %d)" % (what, hour, i)
                              for i, (hour, what) in enumerate(blocks, 3)) + " go to bed at 22:00."

    def hourly_schedule(self, a):
        hour, half, first = re.findall(r"-- (\d\d):00 (AM|PM)\] Activity: (\w+) is", a[5])[-1]
        hour = int(hour) % 12 + (12 if half == "PM" else 0)
        blocks = [(0, "sleeping")] + HOURS[self.person(first)][1]
        return " " + [what for start, what in blocks if start <= hour][-1] + "."

    def task_decomp(self, a):
        first, total = a[2], int(a[6])
        size = max(5, total // len(SUBTASKS) // 5 * 5)
        rows, left = [], total
        for i, what in enumerate(SUBTASKS):
            length = left if i == len(SUBTASKS) - 1 else min(size, left)
            left -= length
            rows.append("%s. (duration in minutes: %d, minutes left: %d)" % (what, length, left))
        return " " + "\n".join(row if i == 0 else "%d) %s is %s" % (i + 1, first, row)
                               for i, row in enumerate(rows))

    def place(self, activity, index):
        return next((p[index] for p in PLACES if p[0] in activity), None)

    def action_sector(self, a):
        return (self.place(a[9], 1) or a[1]) + "}"

    def action_arena(self, a):
        options = a[2].split(", ")
        want = self.place(a[4], 2)
        return (want if want in options else options[0]) + "}"

    def action_object(self, a):
        options = a[1].split(", ")
        return " " + next((p[3] for p in PLACES if p[3] in options), options[0])

    def emoji(self, a):
        return wrap("☕" if "cafe" in a[0] else "\U0001f4d6")

    def event_triple(self, a):
        return " do, %s)" % re.sub(r"[(),]", "", a[1]).strip()

    def object_state(self, a):
        return wrap("in use")

    def revise_schedule(self, a):
        """What is left of the original plan, from the end of the interruption on."""
        now, end = a[11].split("\n")[-1].split(" ~")[0].strip(), a[2].split()[0]
        rows = [re.match(r"(\S+) ~ (\S+) -- (.*)", row).groups()
                for row in a[3].strip().split("\n")]
        left = [(max(start, now), stop, what) for start, stop, what in rows if stop > now]
        text = "\n".join("%s ~ %s -- %s" % row for row in left) or "%s ~ %s -- done" % (now, end)
        return text[text.index("~") + 1:]

    def decide_to_talk(self, a):
        """Yes unless the two have talked before."""
        return " A reason.\nAnswer in yes or no: " + ("no" if a[4] else "yes")

    def decide_to_react(self, a):
        return " A reason.\nAnswer: Option 2"

    def summarize_conversation(self, a):
        return wrap("conversing about the " + self.topic(a))

    def poignancy_event(self, a):
        return wrap("6" if "party" in a[3] or "conversing" in a[3] else "3")

    def poignancy_chat(self, a):
        return wrap("8")

    def focal_points(self, a):
        return wrap(str(["Who is coming to the " + self.topic(a), "What is studied at the library",
                         "Who meets at the cafe"]))

    def focal_points_fallback(self, a):
        return "Who is coming to the cafe\n2) What is studied at the library\n3) Who meets there"

    def insights(self, a):
        return (" The cafe is where people meet (because of 0, 1)\n"
                "2. The %s is the next shared event (because of 2)" % self.topic(a))

    def relationship(self, a):
        return wrap("they know each other from the cafe")

    def next_utterance(self, a):
        said = a[8].count(": ")
        lines = ["Will you be at the party?", "Yes, when is it?", "Tomorrow at five.",
                 "See you there."]
        if self.topic(a) == "day":
            lines = ["How is the day going?", "Well, and yours?", "Busy.", "Until later."]
        return json.dumps({a[11]: lines[min(said, 3)], "over": said >= 3})

    def planning_after_chat(self, a):
        return " remember the %s we talked about" % self.topic(a)

    def memo_after_chat(self, a):
        return wrap("enjoyed talking about the " + self.topic(a))

    def memo_after_chat_fallback(self, a):
        return "enjoyed talking about the " + self.topic(a)

    def whisper(self, a):
        return " There will be a party"

    def revise_identity(self, a):
        return "Status: looking forward to the party."

    def person(self, first):
        return next(n for n in NAMES if n.startswith(first))


def wrap(value):
    return json.dumps({"output": value})


class Model:
    """Stands in for `openai`: recognises the prompt file, scripts the reply, logs the call."""

    def __init__(self, prompt_dir):
        self.script = Script()
        self.templates = []
        for path, name in PROMPTS.items():
            text = (prompt_dir / (path + ".txt")).read_text(encoding="utf-8")
            text = text.split("<commentblockmarker>###</commentblockmarker>")[-1].strip()
            parts = re.split(r"!<INPUT (\d+)>!", text)
            chat = path.startswith("v3_ChatGPT/")
            self.templates.append((sum(map(len, parts[::2])), name, parts, chat))
        self.templates.sort(key=lambda t: -t[0])
        self.unknown = []
        self.reset()

    def reset(self):
        self.log, self.override, self.embedded = [], {}, 0
        self.down = None

    def recognise(self, prompt, chat):
        for _, name, parts, for_chat in self.templates:
            if chat != for_chat:
                continue
            values, at = {}, 0
            for i, literal in enumerate(parts[::2]):
                found = prompt.find(literal, at)
                if found < 0:
                    break
                if i:
                    values.setdefault(int(parts[2 * i - 1]), prompt[at:found])
                at = found + len(literal)
            else:
                if len(parts) > 1 and parts[-1] == "":
                    values[int(parts[-2])] = prompt[at:]
                return name, values
        if "Given the statements above" in prompt or "'s status for" in prompt \
                or "4~6 items" in prompt:
            return "revise_identity", {}
        self.unknown.append(sha(prompt)[:12])
        raise LookupError("prompt not recognised")

    def reply(self, model, prompt, chat=False):
        if self.down:
            self.log.append({"prompt": "any", "model": model})
            raise self.down
        name, values = self.recognise(prompt, chat)
        # Two prompts list memories in the order of a set of objects, which follows memory
        # addresses and changes from run to run. Their words are sorted before hashing.
        same = " ".join(sorted(prompt.split())) if name.startswith("decide_to") else prompt
        self.log.append({"prompt": name, "model": model, "chars": len(prompt),
                         "sha256": sha(same)[:16]})
        scripted = self.override.get(name)
        if isinstance(scripted, list):
            scripted = scripted.pop(0) if scripted else None
        if isinstance(scripted, Exception):
            raise scripted
        if scripted is not None:
            return scripted
        try:
            return getattr(self.script, name)(values)
        except Exception as error:  # upstream would swallow it
            self.unknown.append("%s: %r" % (name, error))
            raise

    def module(self):
        def chat(model, messages, **_):
            text = self.reply(model, messages[0]["content"], chat=True)
            return {"choices": [{"message": {"content": text}}]}

        def completion(model, prompt, **_):
            text = self.reply(model, prompt)
            return types.SimpleNamespace(choices=[types.SimpleNamespace(text=text)])

        def embedding(input, model):
            self.embedded += 1
            if self.down:
                raise self.down
            return {"data": [{"embedding": embed(input[0])}]}

        fake = types.ModuleType("openai")
        fake.ChatCompletion = types.SimpleNamespace(create=chat)
        fake.Completion = types.SimpleNamespace(create=completion)
        fake.Embedding = types.SimpleNamespace(create=embedding)
        return fake


def embed(text, size=32):
    """Texts that share words are close; no model is involved."""
    vector = [0.01] * size
    for word in split_words(text):
        digest = hashlib.sha256(word.encode()).digest()
        vector[digest[0] % size] += 1.0
        vector[digest[1] % size] += 0.5
    return vector


# --- upstream, loaded from the checkout ----------------------------------------------

class Stuck(BaseException):
    """The server slept many times without finishing a step."""


class Events(set):
    """The events on a tile, always walked in the same order.

    Upstream keeps them in plain sets of tuples that hold None. Before Python 3.12 the hash of
    None is a memory address, so the order, and with it what a persona sees first among events
    at one distance, changed from run to run whatever the seeds."""

    def __iter__(self):
        return iter(sorted(super().__iter__(), key=repr))

    def copy(self):
        return Events(self)


class World:
    def __init__(self, root, impl):
        self.root, self.impl = root, impl
        self.tmp = Path(tempfile.mkdtemp(prefix="ga-golden-"))
        self.storage, self.count, self.sleeps = self.tmp / "storage", 0, 0
        self.storage.mkdir()
        (self.tmp / "temp_storage").mkdir()
        front = root / "environment" / "frontend_server"
        shutil.copytree(front / "storage" / BASE, self.storage / BASE)
        assets = str(front / "static_dirs" / "assets")

        self.model = Model(impl / "persona" / "prompt_template")
        settings = types.ModuleType("utils")
        settings.__dict__.update(
            openai_api_key="none", key_owner="none", maze_assets_loc=assets,
            env_matrix=assets + "/the_ville/matrix", env_visuals=assets + "/the_ville/visuals",
            fs_storage=str(self.storage), fs_temp_storage=str(self.tmp / "temp_storage"),
            collision_block_id="32125", debug=True)
        selenium = types.ModuleType("selenium")
        selenium.webdriver = types.ModuleType("selenium.webdriver")
        sys.modules.update(openai=self.model.module(), utils=settings, selenium=selenium)
        sys.modules["selenium.webdriver"] = selenium.webdriver
        time.sleep = self.sleep
        os.chdir(impl)
        sys.path.insert(0, str(impl))
        with quiet():
            import reverie
            import path_finder
            import maze
            import persona.cognitive_modules.converse as converse
            import persona.cognitive_modules.execute as execute
            import persona.cognitive_modules.perceive as perceive
            import persona.cognitive_modules.plan as plan
            import persona.cognitive_modules.reflect as reflect
            import persona.cognitive_modules.retrieve as retrieve
            import persona.prompt_template.gpt_structure as gpt
            import persona.prompt_template.run_gpt_prompt as prompts
        self.reverie, self.path_finder, self.maze = reverie, path_finder, maze
        self.converse, self.execute, self.perceive = converse, execute, perceive
        self.plan, self.reflect, self.retrieve = plan, reflect, retrieve
        self.gpt, self.prompts = gpt, prompts

    def sleep(self, _seconds):
        self.sleeps += 1
        if self.sleeps > 5000:
            raise Stuck()

    def server(self, fork=BASE, seed=7, movement=True):
        """A fresh server on a copy of `fork`.

        The seed simulation has no `movement` folder (git does not keep empty ones) and the
        server does not make it, so the harness does; see server_from_a_clean_checkout."""
        self.count += 1
        self.model.reset()
        random.seed(seed)
        self.sleeps = 0
        with quiet():
            server = self.reverie.ReverieServer(fork, "sim%d" % self.count)
        for row in server.maze.tiles:
            for tile in row:
                tile["events"] = Events(tile["events"])
        if movement:
            (self.folder(server) / "movement").mkdir(exist_ok=True)
        return server

    def folder(self, server):
        return self.storage / server.sim_code

    def step(self, server, steps=1, each=None):
        """Run steps; play the browser by turning each movement file into the next environment."""
        folder = self.folder(server)
        for _ in range(steps):
            self.sleeps = 0
            with quiet():
                server.start_server(1)
            moved = json.loads((folder / "movement" / ("%d.json" % (server.step - 1))).read_text())
            (folder / "environment" / ("%d.json" % server.step)).write_text(json.dumps(
                {n: {"maze": "the_ville", "x": m["movement"][0], "y": m["movement"][1]}
                 for n, m in moved["persona"].items()}))
            if each:
                each(server, moved)

    def at(self, hour, minute=0, names=NAMES, tiles=None):
        """Three personas placed in the world at a given time with a day already planned."""
        server = self.server()
        now = datetime.datetime(2023, 2, 13, hour, minute)
        server.curr_time = now
        for name in names:
            p = server.personas[name]
            p.scratch.curr_time = now
            p.scratch.curr_tile = (tiles or {}).get(name, server.personas_tile[name])
            p.scratch.daily_req = ["one thing at 9:00"]
            blocks = HOURS[name][1]
            hours = [["sleeping", blocks[0][0] * 60]]
            for (start, what), (end, _) in zip(blocks, blocks[1:] + [(24, "")]):
                hours.append([what, (end - start) * 60])
            p.scratch.f_daily_schedule = [row[:] for row in hours]
            p.scratch.f_daily_schedule_hourly_org = [row[:] for row in hours]
        return server


@contextlib.contextmanager
def quiet():
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        yield


def outcome(fn, *args, **kwargs):
    """The value, or the kind of exception that came out."""
    try:
        with quiet():
            return {"returns": plain(fn(*args, **kwargs))}
    except Stuck:
        return {"never returns": True}
    except Exception as error:
        return {"raises": type(error).__name__}


def plain(value):
    if isinstance(value, float):
        return round(value, 6)
    if isinstance(value, (str, int, bool, type(None))):
        return value
    if isinstance(value, dict):
        return {str(k): plain(v) for k, v in value.items()}
    if isinstance(value, (set, frozenset)):
        return sorted((plain(v) for v in value), key=repr)
    if isinstance(value, (list, tuple)):
        return [plain(v) for v in value]
    if isinstance(value, datetime.datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if hasattr(value, "item"):
        return plain(value.item())
    return type(value).__name__


def memory(p, i, text, poignancy=3, kind="event", spo=None, minutes=0, filling=None):
    s, pred, o = spo or (p.name, "do", text)
    when = datetime.datetime(2023, 2, 13, 0, 0) + datetime.timedelta(minutes=minutes or i)
    add = {"event": p.a_mem.add_event, "thought": p.a_mem.add_thought, "chat": p.a_mem.add_chat}
    return add[kind](when, None, s, pred, o, text, {s, o}, poignancy, (text, embed(text)),
                     filling if filling is not None else [])


def acting(p, what, where, minutes=60, start=None, path=()):
    s = p.scratch
    s.act_address, s.act_description, s.act_duration = where, what, minutes
    s.act_event, s.act_obj_event = (p.name, "do", what), (where, "is", "in use")
    s.act_start_time, s.act_pronunciatio = start or s.curr_time, "x"
    s.act_obj_description = "in use"
    s.planned_path = list(path)


# --- the whole simulation --------------------------------------------------------------

def simulate(w):
    """Two game days start here: 8,820 steps, midnight to 00:30 the next day."""
    if hasattr(w, "run"):
        return w.run
    run = w.run = {"actions": {n: [] for n in NAMES}, "tiles": {n: [] for n in NAMES},
                   "chats": [], "days": {}, "digest": hashlib.sha256()}
    seen, talking = {}, {}

    def each(server, moved):
        for name, m in moved["persona"].items():
            s = server.personas[name].scratch
            key = (s.act_description, s.act_address, str(s.act_start_time))
            if seen.get(name) != key:
                seen[name] = key
                run["actions"][name].append({
                    "step": server.step - 1, "at": m["movement"], "do": s.act_description,
                    "where": s.act_address, "minutes": s.act_duration,
                    "event": plain(s.act_event), "object": plain(s.act_obj_event)})
            if server.step % 180 == 0:
                run["tiles"][name].append(m["movement"])
            if m["chat"] and talking.get(name) != m["chat"]:
                run["chats"].append({"step": server.step - 1, "who": name,
                                     "with": s.chatting_with, "lines": m["chat"],
                                     "ends": plain(s.chatting_end_time)})
            talking[name] = m["chat"]
        run["digest"].update(json.dumps(moved, sort_keys=True, ensure_ascii=False).encode())
        if server.step in (1, DAY + 1):
            run["days"][server.step] = {n: {
                "wake": s.scratch.f_daily_schedule_hourly_org[0],
                "daily_req": s.scratch.daily_req, "hourly": s.scratch.f_daily_schedule_hourly_org,
                "currently_is_seed": s.scratch.currently == run["seed"][n]}
                for n, s in server.personas.items()}
            run["days"][server.step] = json.loads(json.dumps(run["days"][server.step]))

    server = run["server"] = w.server()
    run["seed"] = {n: p.scratch.currently for n, p in server.personas.items()}
    w.step(server, DAY + 180, each)
    run["log"], run["embedded"], run["unknown"] = w.model.log, w.model.embedded, w.model.unknown
    run["nodes"] = {n: [{"id": x.node_id, "type": x.type, "depth": x.depth,
                         "created": plain(x.created), "spo": plain(x.spo_summary()),
                         "text": x.description, "poignancy": x.poignancy,
                         "keywords": plain(x.keywords), "filling": plain(x.filling)}
                        for x in p.a_mem.id_to_node.values()]
                    for n, p in server.personas.items()}
    run["schedules"] = {n: plain(p.scratch.f_daily_schedule) for n, p in server.personas.items()}
    return run


@case
def run_plans(w):
    run = simulate(w)
    return {"first step": run["days"][1], "first step of day two": run["days"][DAY + 1],
            "schedule in use at the end": run["schedules"]}


@case
def run_actions(w):
    return simulate(w)["actions"]


@case
def run_movement(w):
    run = simulate(w)
    return {"steps": DAY + 180, "tile every 180 steps": run["tiles"],
            "sha256 of every movement file": run["digest"].hexdigest()}


@case
def run_conversations(w):
    return simulate(w)["chats"]


@case
def run_memory(w):
    out = {}
    for name, nodes in simulate(w)["nodes"].items():
        kinds = collections.Counter(n["type"] for n in nodes)
        out[name] = {"count": dict(sorted(kinds.items())),
                     "thoughts and chats": [n for n in nodes if n["type"] != "event"],
                     "sha256 of every node": sha(json.dumps(nodes, sort_keys=True))}
    return out


@case
def run_model_calls(w):
    run = simulate(w)
    by = collections.Counter((c["prompt"], c["model"]) for c in run["log"])
    return {"calls": len(run["log"]), "embeddings": run["embedded"],
            "not recognised": len(run["unknown"]),
            "by prompt": {"%s (%s)" % k: v for k, v in sorted(by.items())},
            "first 40": run["log"][:40],
            "sha256 of every request": sha(json.dumps(run["log"], sort_keys=True))}


@case
def run_checkpoints(w):
    """Behaviour checkpoints: what a viewer would look for, as yes/no questions on the records."""
    return checkpoints(simulate(w))


def checkpoints(run):
    acts, nodes = run["actions"], run["nodes"]
    first = run["days"][1]
    out = {}
    for name in NAMES:
        others = [n for n in NAMES if n != name]
        thoughts = [n for n in nodes[name] if n["type"] == "thought"]
        chats = [c for c in run["chats"] if c["who"] == name]
        after = [a for a in acts[name] if chats and a["step"] > chats[0]["step"]]
        by_day = [a for a in acts[name] if a["step"] < DAY]
        out[name] = {
            "B1 sleeps until the planned hour, then acts":
                by_day[0]["do"] == "sleeping"
                and by_day[1]["step"] >= first[name]["hourly"][0][1] * 6 - 6,
            "B2 the plan covers 24 hours": sum(m for _, m in first[name]["hourly"]) == 1440,
            "B3 visits a place outside the home":
                len({a["where"].split(":")[1] for a in by_day if ":" in a["where"]}) > 1,
            "B4 perceives another agent and remembers it":
                any(n["type"] == "event" and n["spo"][0] in others for n in nodes[name]),
            "B5 holds a conversation; both sides keep it":
                bool(chats) and any(n["type"] == "chat" for n in nodes[name]),
            "B6 takes a thought away from the conversation":
                any(n["text"].startswith("For %s's planning" % name) for n in thoughts),
            "B7 goes back to a plan afterwards":
                bool(after) and "conversing" not in after[0]["do"],
            "B8 reflects, citing memories":
                any(n["filling"] and n["depth"] > 1 for n in thoughts),
            "B9 knows about the party (only Isabella starts with it)":
                name == ISABELLA or any("party" in n["text"] for n in nodes[name]),
            "B10 has a plan for day two":
                sum(m for _, m in run["days"][DAY + 1][name]["hourly"]) == 1440,
        }
    return out


@case
def run_save_restore(w):
    """Stop, save and fork while Isabella is walking: the same as not stopping?"""
    def upto(server, steps):
        rows = []
        w.step(server, steps, lambda s, m: rows.append(m))
        return rows
    whole = w.server()
    upto(whole, 2885)
    random.seed(11)
    straight = upto(whole, 600)
    first = w.server()
    upto(first, 2885)
    with quiet():
        first.save()
    kept = [{k: getattr(first.personas[n].scratch, k) for k in ("curr_time", "act_address",
            "act_description", "planned_path", "importance_trigger_curr")} for n in NAMES]
    accessed = [[x.last_accessed for x in first.personas[n].a_mem.id_to_node.values()]
                for n in NAMES]
    code = first.sim_code
    second = w.server(fork=code)
    back = [{k: getattr(second.personas[n].scratch, k) for k in kept[0]} for n in NAMES]
    accessed_back = [[x.last_accessed for x in second.personas[n].a_mem.id_to_node.values()]
                     for n in NAMES]
    tiles = [sorted(map(str, first.maze.tiles[y][x]["events"])) !=
             sorted(map(str, second.maze.tiles[y][x]["events"]))
             for y in range(first.maze.maze_height) for x in range(first.maze.maze_width)]
    random.seed(11)
    resumed = upto(second, 600)
    return {"step and time kept": [second.step, plain(second.curr_time)],
            "persona state kept": plain(kept) == plain(back), "state": plain(back),
            "last_accessed kept": accessed == accessed_back,
            "nodes whose last_accessed changed": [
                sum(a != b for a, b in zip(x, y)) for x, y in zip(accessed, accessed_back)],
            "map tiles whose events differ": sum(tiles),
            "next 600 steps the same": straight == resumed,
            "first step that differs": next(
                (i for i, (a, b) in enumerate(zip(straight, resumed)) if a != b), None)}


# --- one contract line at a time ----------------------------------------------------------

@case
def world_loads(w):
    s = w.server()
    m = s.maze
    return {"size": [m.maze_width, m.maze_height, m.sq_tile_size],
            "addresses": len(m.address_tiles),
            "sectors": sorted({t["sector"] for row in m.tiles for t in row if t["sector"]}),
            "blocked tiles": sum(t["collision"] for row in m.tiles for t in row),
            "personas": {n: {"tile": plain(s.personas_tile[n]),
                             "knows": plain({k: sorted(v) for k, v in
                                             p.s_mem.tree["the Ville"].items()}),
                             "nodes": len(p.a_mem.id_to_node)}
                         for n, p in s.personas.items()},
            "clock": [plain(s.curr_time), s.sec_per_step, s.step]}


@case
def nearby_tiles(w):
    m = w.server().maze
    corner = m.get_nearby_tiles((m.maze_width - 1, m.maze_height - 1), 1)
    middle = m.get_nearby_tiles((50, 50), 1)
    return {"middle": plain(middle), "bottom right corner": plain(corner),
            "corner sees its own tile": (m.maze_width - 1, m.maze_height - 1) in corner}


@case
def path_finding(w):
    find = w.path_finder.path_finder
    grid = ["0000", "0110", "0000"]
    grid = [list(r) for r in grid]
    walled = [list(r) for r in ["010", "010", "010"]]
    long = [["0"] * 400]
    return {"around a wall": outcome(find, grid, (0, 1), (3, 1), "1"),
            "to itself": outcome(find, grid, (0, 0), (0, 0), "1"),
            "no way through": outcome(find, walled, (0, 0), (2, 0), "1"),
            "140 tiles straight": len(find(long, (0, 0), (140, 0), "1")),
            "160 tiles straight": outcome(find, long, (0, 0), (160, 0), "1")}


@case
def perceive_filters(w):
    s = w.at(9)
    p, m = s.personas[ISABELLA], s.maze
    seats = sorted(m.address_tiles[CAFE])
    here = p.scratch.curr_tile = seats[len(seats) // 2]
    near = sorted((t for t in seats if t != here), key=lambda t: (math.dist(t, here), t))
    other = next(t for t in m.get_nearby_tiles(here, 8)
                 if m.get_tile_path(t, "arena") != CAFE)
    for i in range(10):
        m.tiles[near[i * 3][1]][near[i * 3][0]]["events"] = {("Guest %d" % i, "do", "a", "eating")}
    m.tiles[other[1]][other[0]]["events"] = {("Passer-by", "do", "b", "walking")}
    p.scratch.att_bandwidth, p.scratch.retention = 4, 2
    rows = []
    for _ in range(3):
        with quiet():
            got = w.perceive.perceive(p, m)
        rows.append([[n.subject, n.description, n.poignancy] for n in got])
        p.scratch.curr_time += datetime.timedelta(seconds=10)
    return {"three looks at the same scene": rows,
            "importance left": p.scratch.importance_trigger_curr,
            "importance count": p.scratch.importance_ele_n}


@case
def perceive_idle_costs_nothing(w):
    s = w.at(9)
    p, m = s.personas[ISABELLA], s.maze
    here = p.scratch.curr_tile = sorted(m.address_tiles[CAFE])[40]
    for row in m.tiles:
        for t in row:
            t["events"] = set()
    m.tiles[here[1]][here[0]]["events"] = {(CAFE + ":piano", None, None, None)}
    with quiet():
        got = w.perceive.perceive(p, m)
    return {"remembered": [[n.description, n.poignancy] for n in got],
            "model calls": len(w.model.log), "embeddings": w.model.embedded}


@case
def retrieve_scores(w):
    """Same poignancy, same relevance: only recency is left to order the memories."""
    p = w.at(9).personas[ISABELLA]
    p.a_mem.seq_event, p.a_mem.seq_thought = [], []
    for i in range(1, 6):
        memory(p, i, "same words %s" % ("." * i))
    nodes = sorted(p.a_mem.seq_event, key=lambda n: n.last_accessed)
    recency = w.retrieve.extract_recency(p, nodes)
    with quiet():
        got = w.retrieve.new_retrieve(p, ["same words"], 2)["same words"]
    memory(p, 9, "a wedding", poignancy=9)
    memory(p, 10, "library shelf", poignancy=1)
    with quiet():
        both = w.retrieve.new_retrieve(p, ["library shelf"], 2)["library shelf"]
    return {"oldest to newest": [plain(recency[n.node_id]) for n in nodes],
            "top 2 when all else is equal, by age (1 = oldest)":
                [len(n.description.split()[-1]) for n in got],
            "retrieved nodes are stamped with the current time":
                all(n.last_accessed == p.scratch.curr_time for n in got),
            "relevance and poignancy": [n.description for n in both]}


@case
def retrieve_empty_memory(w):
    p = w.at(9).personas[ISABELLA]
    p.a_mem.seq_event, p.a_mem.seq_thought = [], []
    return {"no memories": outcome(w.retrieve.new_retrieve, p, ["anything"]),
            "only idle ones": (memory(p, 1, "bed is idle"),
                               outcome(w.retrieve.new_retrieve, p, ["anything"]))[1]}


@case
def retrieve_by_keyword(w):
    """Keywords are stored in lower case and looked up as given."""
    p = w.at(9).personas[ISABELLA]
    memory(p, 1, "Klaus Mueller is reading", spo=(KLAUS, "read", "book"))
    memory(p, 2, "Klaus likes sociology", kind="thought", spo=(KLAUS, "like", "sociology"))
    m = p.a_mem
    return {"stored under": sorted(k for k in m.kw_to_event if "klaus" in k),
            "events for a person": len(m.retrieve_relevant_events(KLAUS, "x", "y")),
            "thoughts for a person": len(m.retrieve_relevant_thoughts(KLAUS, "x", "y")),
            "events for a lower-case object": len(m.retrieve_relevant_events("x", "y", "book")),
            "events for a full address":
                len(m.retrieve_relevant_events(CAFE + ":book", "x", "y"))}


@case
def memory_nodes(w):
    p = w.at(9).personas[ISABELLA]
    start = len(p.a_mem.id_to_node)
    a = memory(p, 1, "Isabella Rodriguez is cooking (stirring the soup)")
    b = memory(p, 2, "a first thought", kind="thought", filling=[a.node_id])
    c = memory(p, 3, "a second thought", kind="thought", filling=[b.node_id, a.node_id])
    d = memory(p, 4, "a thought with a missing source", kind="thought", filling=["node_9999"])
    e = memory(p, 5, "Isabella Rodriguez is idle", spo=(ISABELLA, "is", "idle"))
    return {"numbering": [int(n.node_id.split("_")[1]) - start for n in (a, b, c, d, e)],
            "description": a.description, "embedding key": a.embedding_key,
            "depth": [n.depth for n in (a, b, c, d)],
            "strength ignores idle": p.a_mem.kw_strength_event.get("idle"),
            "newest first": [n.node_id for n in p.a_mem.seq_thought[:3]] ==
                            [d.node_id, c.node_id, b.node_id]}


@case
def plan_wake_up_hour(w):
    p = w.at(0).personas[ISABELLA]
    out = {}
    for reply in [" 6am", " 11AM\n", " 6:00 am", " six", " 1pm", ""]:
        w.model.reset()
        w.model.override["wake_up_hour"] = [reply] * 5
        out[repr(reply)] = dict(outcome(w.plan.generate_wake_up_hour, p), calls=len(w.model.log))
    return out


@case
def plan_daily_list(w):
    p = w.at(0).personas[ISABELLA]
    out = {}
    for label, reply in {"two items after the first": " open the cafe at 8:00, 3) close it at 20:00.",
                         "five items": " a at 8:00, 3) b at 9:00, 4) c at 10:00, 5) d at 11:00.",
                         "ends in a bracket": " a at 8:00, 3) b at 9:00 (late)"}.items():
        w.model.reset()
        w.model.override["daily_plan"] = [reply] * 5
        out[label] = outcome(w.plan.generate_first_daily_plan, p, 6)
        out[label]["calls"] = len(w.model.log)
    return out


@case
def plan_hourly_schedule(w):
    p = w.at(0).personas[ISABELLA]
    with quiet():
        varied = w.plan.generate_hourly_schedule(p, 6)
    calls = len(w.model.log)
    w.model.reset()
    w.model.override["hourly_schedule"] = ["working"] * 200
    with quiet():
        dull = w.plan.generate_hourly_schedule(p, 6)
    return {"five or more activities": {"schedule": varied, "calls": calls},
            "fewer than five": {"schedule": dull, "calls": len(w.model.log)}}


@case
def plan_task_decomposition(w):
    p = w.at(9).personas[ISABELLA]
    row = "%s. (duration in minutes: %d, minutes left: 0)"
    later = "2) Isabella is " + row
    replies = {
        "sums to the block": row % ("one", 30) + "\n" + later % ("two", 30),
        "too short": row % ("one", 30) + "\n" + later % ("two", 10),
        "too long": row % ("one", 30) + "\n" + later % ("two", 60),
        "not a multiple of five": row % ("one", 33) + "\n" + later % ("two", 27),
        "no durations": "one and then two",
        "empty": ""}
    out = {}
    for label, reply in replies.items():
        w.model.reset()
        w.model.override["task_decomp"] = [reply] * 5
        out[label] = outcome(w.plan.generate_task_decomp, p, "cooking", 60)
        out[label]["calls"] = len(w.model.log)
    w.model.reset()
    w.model.override["task_decomp"] = [row % ("one", 40)]
    out["30-minute block, reply says 40"] = outcome(w.plan.generate_task_decomp, p, "cooking", 30)
    return out


@case
def plan_decomposes_ahead(w):
    """A new action opens up the block one hour ahead, not blocks spent asleep."""
    out = {}
    for hour in (7, 12, 21, 23):
        s = w.at(hour)
        p = s.personas[ISABELLA]
        with quiet():
            w.plan._determine_action(p, s.maze)
        out["at %02d:00" % hour] = {
            "opened": sorted({r[0].split(" (")[0] for r in p.scratch.f_daily_schedule
                              if " (" in r[0]}),
            "last rows": p.scratch.f_daily_schedule[-2:],
            "action": [p.scratch.act_description, p.scratch.act_duration, p.scratch.act_address]}
    return out


@case
def plan_filler_row(w):
    """Every new action appends a sleeping row, also when nothing is missing from the day."""
    s = w.at(9)
    p = s.personas[ISABELLA]
    rows = []
    for _ in range(3):
        with quiet():
            w.plan._determine_action(p, s.maze)
        rows.append([r for r in p.scratch.f_daily_schedule if r[1] <= 0])
    return {"rows of zero length after 1, 2 and 3 actions": rows}


@case
def plan_places(w):
    """Which wrong place names are caught."""
    out = {}
    for label, override in {"as scripted": {},
                            "unknown sector": {"action_sector": ["Atlantis}"]},
                            "unknown arena": {"action_arena": ["ballroom}"]},
                            "unusable arena": {"action_arena": ["no bracket"] * 5},
                            "unknown object": {"action_object": ["throne"]}}.items():
        s = w.at(12)
        p = s.personas[ISABELLA]
        w.model.override.update(override)
        done = outcome(w.plan._determine_action, p, s.maze)
        out[label] = {"plan": done, "address": p.scratch.act_address}
        if p.scratch.act_address:
            moved = outcome(w.execute.execute, p, s.maze, s.personas, p.scratch.act_address)
            out[label]["execute"] = {k: "a tile" if k == "returns" else v
                                     for k, v in moved.items()}
    return out


@case
def plan_emoji(w):
    """Cut to three characters, whatever they are."""
    p = w.at(9).personas[ISABELLA]
    out = {}
    for reply in ["\u2615", "\U0001f4d6\u2615\U0001f4d6\u2615", "coffee"]:
        w.model.override["emoji"] = [wrap(reply)]
        out[reply] = outcome(w.plan.generate_action_pronunciatio, "cooking", p)
    return out


@case
def step_length(w):
    """Two hours from 09:00 with steps of 10, 20 and 7 seconds."""
    out = {}
    for seconds in (10, 20, 7):
        s = w.at(9)
        s.sec_per_step = seconds
        seen = {n: [] for n in NAMES}

        def each(server, moved):
            for n, p in server.personas.items():
                key = [plain(p.scratch.act_start_time)[11:], p.scratch.act_description]
                if key not in seen[n]:
                    seen[n].append(key)
        w.step(s, 7200 // seconds, each)
        out["%d seconds" % seconds] = {
            "actions started": {n: len(v) for n, v in seen.items()},
            "chats remembered": sum(len(p.a_mem.seq_chat) for p in s.personas.values()),
            "thoughts kept from chats": sum("we talked about" in t.description
                                            for p in s.personas.values()
                                            for t in p.a_mem.seq_thought)}
    return out


@case
def act_finishes_on_the_second(w):
    p = w.at(9).personas[ISABELLA]
    s = p.scratch
    out = {}
    for label, start, look in [("start 09:00:00", (9, 0, 0), (9, 30, 0)),
                               ("start 09:00:20, rounded up", (9, 0, 20), (9, 31, 0)),
                               ("ten seconds late", (9, 0, 0), (9, 30, 10)),
                               ("next day, same clock", (9, 0, 0), (33, 30, 0))]:
        acting(p, "x", "y", 30, datetime.datetime(2023, 2, 13, *start))
        s.curr_time = (datetime.datetime(2023, 2, 13) +
                       datetime.timedelta(hours=look[0], minutes=look[1], seconds=look[2]))
        out[label] = s.act_check_finished()
    return out


def meeting(w, hour=12, minute=0, **changes):
    """Isabella notices Maria, both at the cafe."""
    s = w.at(hour, minute)
    a, b = s.personas[ISABELLA], s.personas[MARIA]
    seats = sorted(s.maze.address_tiles[CAFE])
    for p, tile in ((a, seats[40]), (b, seats[44])):
        p.scratch.curr_tile = tile
        acting(p, "having lunch (eating)", CAFE + ":cafe customer seating", path=[tile])
    for key, value in changes.items():
        who, field = key.split("__")
        setattr({"a": a, "b": b}[who].scratch, field, value)
    memory(b, 1, "Isabella Rodriguez is having lunch", spo=(ISABELLA, "do", "lunch"))
    node = memory(a, 1, "Maria Lopez is having lunch", spo=(MARIA, "do", "lunch"))
    return s, a, b, {"curr_event": node, "events": [node], "thoughts": []}


@case
def react_when_they_may_talk(w):
    variants = {
        "both awake and free": {},
        "target asleep": {"b__act_description": "sleeping"},
        "self asleep": {"a__act_description": "sleeping"},
        "target asleep in other words": {"b__act_description": "asleep"},
        "target waiting": {"b__act_address": "<waiting> 1 1"},
        "target already talking": {"b__chatting_with": KLAUS},
        "self already talking": {"a__chatting_with": KLAUS},
        "talked recently": {"a__chatting_with_buffer": {MARIA: 1}},
        "buffer used up": {"a__chatting_with_buffer": {MARIA: 0}},
        "target has not acted yet": {"b__act_address": None}}
    out = {}
    for label, changes in variants.items():
        s, a, _, seen = meeting(w, **changes)
        out[label] = outcome(w.plan._should_react, a, seen, s.personas)
        out[label]["asked"] = [c["prompt"] for c in w.model.log]
    s, a, _, seen = meeting(w, hour=23)
    out["at 23:00"] = outcome(w.plan._should_react, a, seen, s.personas)
    s, a, _, seen = meeting(w)
    w.model.override["decide_to_talk"] = ["I cannot say"] * 5
    out["unusable answer"] = outcome(w.plan._should_react, a, seen, s.personas)
    out["unusable answer"]["asked"] = len(w.model.log)
    return out


@case
def react_by_waiting(w):
    out = {}
    for option in ("1", "2", "3", "7"):
        s, a, b, seen = meeting(w, minute=10)
        b.scratch.act_start_time = datetime.datetime(2023, 2, 13, 12, 0)
        w.model.override.update(decide_to_talk=["Answer in yes or no: no"],
                                decide_to_react=["Answer: Option " + option] * 5)
        out["option " + option] = outcome(w.plan._should_react, a, seen, s.personas)
        mode = out["option " + option].get("returns")
        if mode:
            with quiet():
                w.plan._wait_react(a, mode)
            out["option " + option]["then"] = [a.scratch.act_address, a.scratch.act_description,
                                               a.scratch.act_duration]
    s, a, b, seen = meeting(w, a__planned_path=[])
    w.model.override["decide_to_talk"] = ["Answer in yes or no: no"]
    out["already arrived"] = outcome(w.plan._should_react, a, seen, s.personas)
    return out


@case
def react_by_talking(w):
    s, a, b, seen = meeting(w, minute=10)
    with quiet():
        w.plan._chat_react(s.maze, a, seen, "chat with " + MARIA, s.personas)
    return {p.name: {"address": p.scratch.act_address, "doing": p.scratch.act_description,
                     "minutes": p.scratch.act_duration, "ends": plain(p.scratch.chatting_end_time),
                     "buffer": p.scratch.chatting_with_buffer, "chat": p.scratch.chat,
                     "schedule": plain(p.scratch.f_daily_schedule),
                     "minutes in schedule": sum(r[1] for r in p.scratch.f_daily_schedule)}
            for p in (a, b)}


@case
def react_in_the_last_block(w):
    """A reaction inside the final block of the day, by the length of that block."""
    out = {}
    for label, minutes in (("last block 60 minutes", 60), ("last block 120 minutes", 120)):
        s = w.at(22, 30)
        a = s.personas[ISABELLA]
        rows = [["sleeping", 360], ["working", 1080 - minutes], ["reading (a book)", minutes]]
        a.scratch.f_daily_schedule = [r[:] for r in rows]
        a.scratch.f_daily_schedule_hourly_org = [r[:] for r in rows]
        a.scratch.curr_time = (datetime.datetime(2023, 2, 13) +
                               datetime.timedelta(minutes=1440 - minutes + 10))
        acting(a, "reading (a book)", CAFE + ":piano")
        out[label] = outcome(w.plan._wait_react, a, "wait: February 13, 2023, 23:40:00")
    return out


@case
def talk_ends(w):
    """The conversation stops when a speaker says so, or after eight turns each."""
    out = {}
    line = '{"line": "hello", "over": %s}'
    for label, replies in {"as scripted": None,
                           "never over": [line % "false"] * 40,
                           "first speaker ends it": [line % "true"],
                           "not JSON": ["hello"] * 60}.items():
        s, a, b, _ = meeting(w)
        if replies:
            w.model.override["next_utterance"] = replies
        got = outcome(w.converse.agent_chat_v2, s.maze, a, b)
        rows = got.get("returns")
        out[label] = {"lines": len(rows), "last": rows[-1]} if rows else got
        out[label]["model calls"] = len(w.model.log)
    return out


@case
def reflect_trigger(w):
    out = {}
    for left in (1, 0, -5):
        p = w.at(9).personas[ISABELLA]
        for i, text in enumerate(["a party at the cafe", "a talk at the library", "a walk"], 1):
            memory(p, i, text)
        p.scratch.importance_trigger_curr, p.scratch.importance_ele_n = left, 3
        before = set(p.a_mem.id_to_node)
        with quiet():
            w.reflect.reflect(p)
        new = [n for k, n in p.a_mem.id_to_node.items() if k not in before]
        out["importance left %d" % left] = {
            "thoughts": [[n.description, n.depth, len(n.filling), plain(n.expiration)]
                         for n in new],
            "counters after": [p.scratch.importance_trigger_curr, p.scratch.importance_ele_n],
            "model calls": dict(collections.Counter(c["prompt"] for c in w.model.log))}
    return out


@case
def reflect_failures(w):
    """What is remembered when the insight reply cannot be used."""
    out = {}
    for label, reply in {"no evidence given": " People like the cafe",
                         "evidence out of range": " People like the cafe (because of 99)",
                         "service down": RuntimeError("down")}.items():
        p = w.at(9).personas[ISABELLA]
        nodes = [memory(p, i, t) for i, t in enumerate(["a party", "a talk"], 1)]
        w.model.override["insights"] = reply if isinstance(reply, Exception) else [reply] * 5
        out[label] = outcome(w.reflect.generate_insights_and_evidence, p, nodes, 5)
    return out


@case
def reflect_question_formats(w):
    """The questions reflection asks itself, by the shape of the chat reply."""
    out = {}
    for label, reply in {"a list written as a string": wrap('["one", "two"]'),
                         "a JSON list": wrap(["one", "two"]),
                         "a plain sentence": wrap("one and two")}.items():
        p = w.at(9).personas[ISABELLA]
        for i, text in enumerate(["a party", "a talk"], 1):
            memory(p, i, text)
        w.model.override["focal_points"] = [reply] * 3
        out[label] = dict(outcome(w.reflect.generate_focal_points, p, 3),
                          asked=[c["prompt"] for c in w.model.log])
    return out


@case
def reflect_after_talking(w):
    """Conversation memories are written on one exact step before the end."""
    out = {}
    for label, seconds in (("20 seconds before", 20), ("10 seconds before", 10),
                           ("5 seconds before", 5), ("at the end", 0)):
        p = w.at(9).personas[ISABELLA]
        memory(p, 1, "conversing about a party", kind="chat", spo=(ISABELLA, "chat with", MARIA))
        before = len(p.a_mem.seq_thought)
        s = p.scratch
        s.chatting_with, s.chat = MARIA, [[ISABELLA, "hello"], [MARIA, "hi"]]
        s.chatting_end_time = s.curr_time + datetime.timedelta(seconds=seconds)
        with quiet():
            w.reflect.reflect(p)
        out[label] = [n.description for n in p.a_mem.seq_thought[:len(p.a_mem.seq_thought) - before]]
    return out


@case
def execute_targets(w):
    s = w.at(9)
    p, m = s.personas[ISABELLA], s.maze
    seats = sorted(m.address_tiles[CAFE])
    p.scratch.curr_tile, s.personas[MARIA].scratch.curr_tile = seats[40], seats[49]
    out = {}
    for plan in [CAFE + ":piano", "<persona> " + MARIA, "<waiting> %d %d" % seats[42],
                 CAFE + ":<random>", CAFE + ":throne", "the Ville:Atlantis"]:
        p.scratch.act_path_set, p.scratch.planned_path = False, []
        random.seed(3)
        got = outcome(w.execute.execute, p, m, s.personas, plan)
        if "returns" in got:
            path = p.scratch.planned_path
            end = path[-1] if path else got["returns"][0]
            got = {"next": got["returns"][0], "steps after": len(path),
                   "ends at": m.get_tile_path(end, "game_object")}
        out[plan] = got
    return out


@case
def execute_out_of_reach(w):
    """A target beyond the search limit, on open ground."""
    s = w.at(9)
    p, m = s.personas[ISABELLA], s.maze
    m.collision_maze = [["0"] * 400 for _ in range(m.maze_height)]
    p.scratch.curr_tile = (0, 0)
    p.scratch.act_path_set = False
    m.tiles[0] = m.tiles[0] + [m.tiles[0][-1]] * 300
    with quiet():
        tile, _, _ = w.execute.execute(p, m, s.personas, "<waiting> 200 0")
    return {"asked for": [200, 0], "next tile": plain(tile),
            "steps planned after it": len(p.scratch.planned_path),
            "path marked as set": p.scratch.act_path_set}


@case
def model_errors_become_text(w):
    """The client raises; what does the rest of the program receive?"""
    down = RuntimeError("down")
    s = w.at(12)
    p = s.personas[ISABELLA]
    out = {"raw": {}, "by question": {}}
    w.model.down = down
    param = {k: 0 for k in ("temperature", "max_tokens", "top_p", "frequency_penalty",
                            "presence_penalty", "stream", "stop")}
    out["raw"] = {"completion": outcome(w.gpt.GPT_request, "x", dict(param, engine="e")),
                  "chat": outcome(w.gpt.ChatGPT_request, "x"),
                  "chat, no wrapper": outcome(w.gpt.ChatGPT_single_request, "x"),
                  "embedding": outcome(w.gpt.get_embedding, "x")}
    x = w.plan
    for label, fn, args in [
            ("wake-up hour", x.generate_wake_up_hour, (p,)),
            ("daily plan", x.generate_first_daily_plan, (p, 6)),
            ("task decomposition", x.generate_task_decomp, (p, "cooking", 60)),
            ("sector", x.generate_action_sector, ("cooking", p, s.maze)),
            ("arena", x.generate_action_arena, ("cooking", p, s.maze, "the Ville", "Hobbs Cafe")),
            ("emoji", x.generate_action_pronunciatio, ("cooking", p)),
            ("event triple", x.generate_action_event_triple, ("cooking", p)),
            ("object state", x.generate_act_obj_desc, ("piano", "playing", p)),
            ("conversation summary", x.generate_convo_summary, (p, [["a", "b"]])),
            ("poignancy", w.perceive.generate_poig_score, (p, "event", "a party")),
            ("focal points", w.reflect.generate_focal_points, (p, 3))]:
        w.model.log.clear()
        out["by question"][label] = dict(outcome(fn, *args), calls=len(w.model.log))
    with quiet():
        out["schedule hour"] = w.plan.generate_hourly_schedule(p, 6)
    return out


@case
def second_day(w):
    """What midnight changes and what it leaves alone."""
    p = w.at(0).personas[ISABELLA]
    p.scratch.curr_time = datetime.datetime(2023, 2, 14)
    for i, text in enumerate(["a party at the cafe", "a walk"], 1):
        memory(p, i, text)
    before = list(p.scratch.daily_req)
    with quiet():
        w.plan._long_term_planning(p, "New day")
    node = p.a_mem.seq_thought[0]
    return {"currently": p.scratch.currently, "daily_plan_req": p.scratch.daily_plan_req,
            "daily_req unchanged": p.scratch.daily_req == before,
            "plan written to memory": [node.description, plain(node.spo_summary())]}


@case
def server_from_a_clean_checkout(w):
    """The README's first run, with nothing added by hand."""
    s = w.server(movement=False)
    return {"folders in the seed": sorted(x.name for x in (w.storage / BASE).iterdir()),
            "first step": outcome(s.start_server, 1),
            "model calls made before that": len(w.model.log),
            "server step and clock": [s.step, plain(s.curr_time)],
            "persona clocks": {n: plain(p.scratch.curr_time) for n, p in s.personas.items()}}


@case
def server_environment_files(w):
    out = {}
    s = w.server()
    env = w.folder(s) / "environment" / "0.json"
    env.write_text("{")
    out["first file unreadable"] = outcome(s.start_server, 1)
    s = w.server()
    (w.folder(s) / "environment" / "0.json").unlink()
    out["file never arrives"] = outcome(s.start_server, 1)
    s = w.server()
    w.step(s, 1)
    folder = w.folder(s) / "environment"
    (folder / "1.json").write_text("{")
    out["later call, unreadable"] = outcome(s.start_server, 1)
    s = w.server()
    out["zero steps"] = outcome(s.start_server, 0)
    return out


@case
def server_first_step_without_the_model(w):
    """Every text request fails during the first step, embeddings work."""
    s = w.server()
    openai, down = sys.modules["openai"], RuntimeError("down")

    def failing(**_):
        raise down
    kept = openai.ChatCompletion.create, openai.Completion.create
    openai.ChatCompletion.create = openai.Completion.create = failing
    first = outcome(s.start_server, 1)
    openai.ChatCompletion.create, openai.Completion.create = kept
    return {"step": first, "server step and clock": [s.step, plain(s.curr_time)],
            "schedules": {n: plain(p.scratch.f_daily_schedule_hourly_org)
                          for n, p in s.personas.items()},
            "doing": {n: p.scratch.act_description for n, p in s.personas.items()}}


@case
def server_embedding_failure_mid_step(w):
    """The second persona's embedding call fails: the first has already moved on."""
    s = w.server()
    module = sys.modules["openai"].Embedding
    create, calls = module.create, []

    def failing(input, model):
        calls.append(1)
        if len(calls) == 2:
            raise RuntimeError("down")
        return create(input=input, model=model)
    module.create = failing
    first = outcome(s.start_server, 1)
    module.create = create
    return {"step": first, "server step and clock": [s.step, plain(s.curr_time)],
            "persona clocks": {n: plain(p.scratch.curr_time) for n, p in s.personas.items()},
            "movement file written": (w.folder(s) / "movement" / "0.json").exists(),
            "asked to save": outcome(s.save),
            "running the step again": outcome(s.start_server, 1),
            "daily plans in memory afterwards": {
                n: sum(x.predicate == "plan" for x in p.a_mem.seq_thought)
                for n, p in s.personas.items()}}


def console(w, server, lines):
    """Type lines at the prompt; return what was printed."""
    given = iter(lines)
    out = io.StringIO()
    real, builtins.input = builtins.input, lambda *_: next(given)
    w.reverie.rs = server
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try:
                server.open_server()
                ended = "returned"
            except StopIteration:
                ended = "still open"
    finally:
        builtins.input = real
    return {"ended": ended, "errors": out.getvalue().count("Error.")}


@case
def console_commands(w):
    out = {}
    s = w.server()
    folder = w.folder(s)
    out["save before the first step"] = console(w, s, ["save"])
    s = w.server()
    folder = w.folder(s)
    out["run, time, save, fin"] = console(w, s, ["run 1", "print current time", "save", "fin"])
    out["saved"] = json.loads((folder / "reverie" / "meta.json").read_text())
    s = w.server()
    w.step(s, 1)
    p = s.personas[ISABELLA]
    out["chat list, none yet"] = console(
        w, s, ["print persona associative memory (chat) " + ISABELLA])
    memory(p, 1, "conversing", kind="chat", spo=(ISABELLA, "chat with", MARIA), filling=[["a", "b"]])
    out["chat list, one chat"] = console(
        w, s, ["print persona associative memory (chat) " + ISABELLA])
    out["misspelt command"] = console(w, s, ["rum 1"])
    out["exit"] = console(w, s, ["exit"])
    out["folder left after exit"] = w.folder(s).exists()
    return out


# --- record and check ------------------------------------------------------------------------

def run_case(w, name, checking):
    try:
        result = CASES[name](w)
    except Exception as error:
        if not checking:
            raise
        return {"the case itself raised": type(error).__name__}
    if w.model.unknown:
        raise SystemExit("%s: no scripted reply for %s" % (name, w.model.unknown[:3]))
    return json.loads(json.dumps(result, ensure_ascii=False))


def all_results(checking=False):
    root = Path(os.environ["GA_ROOT"]).resolve()
    impl = Path(os.environ.get("GA_IMPL") or root / "reverie" / "backend_server").resolve()
    w = World(root, impl)
    only = os.environ.get("GA_ONLY")
    try:
        return {name: run_case(w, name, checking) for name in CASES if not only or re.search(only, name)}
    finally:
        os.chdir(HERE)
        shutil.rmtree(w.tmp)


def dump(value):
    return json.dumps(value, indent=1, ensure_ascii=False) + "\n"


def manifest():
    return "".join("%s  expected/%s\n" % (hashlib.sha256(p.read_bytes()).hexdigest(), p.name)
                   for p in sorted(EXPECTED.glob("*.json")))


def main(command):
    if command == "record":
        EXPECTED.mkdir(exist_ok=True)
        results = all_results()
        for name, value in results.items():
            (EXPECTED / (name + ".json")).write_text(dump(value), encoding="utf-8")
        MANIFEST.write_text(manifest(), encoding="utf-8")
        print("recorded %d cases" % len(results))
        return 0
    if command != "check":
        print(__doc__)
        return 2
    if not MANIFEST.exists() or manifest() != MANIFEST.read_text(encoding="utf-8"):
        print("expected/ does not match MANIFEST.sha256 (fixtures were edited)")
        return 1
    if {p.stem for p in EXPECTED.iterdir()} != set(CASES):
        print("the cases here are not the ones in expected/")
        return 1
    results, bad = all_results(checking=True), 0
    for name, value in results.items():
        path = EXPECTED / (name + ".json")
        if not path.exists() or path.read_text(encoding="utf-8") != dump(value):
            print("DIFF %s" % name)
            bad += 1
    print("%d/%d cases equal" % (len(results) - bad, len(results)))
    if len(results) < len(CASES):
        print("GA_ONLY left %d out: this is no pass of the gate" % (len(CASES) - len(results)))
        return 1
    return 1 if bad else 0


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    if os.environ.get("PYTHONHASHSEED") != "0":  # sets of strings are iterated by upstream
        os.environ["PYTHONHASHSEED"] = "0"
        os.execv(sys.executable, [sys.executable, os.path.abspath(__file__)] + sys.argv[1:])
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else ""))
