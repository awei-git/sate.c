"""The candidate world: where what a task writes waits until the task is accepted.

A task that can write does not write to the world it was given. Its write tools act on a copy,
kept under the system's state by the task's id, and so do the tools of every system it calls:
they are handed the same copy. When the task's Output is accepted, the files that changed inside
the write scopes of the tree are put into the world: each is checked against what it was when
the copy was made, replaced whole and read back, and if one of them cannot be, the ones already
put are put back. Any other Output leaves the world exactly as it was.

A copy that was not put into the world stays where it is, and a human can look at what the run
had done. A run that did not end accepted is over, whether it was turned down (blocked, not
accepted) or broke off (stopped, error): its copy is set aside under another name, and a later run
of the same task starts from the world as it is then. A run that broke off is not gone on from:
what it wrote was never checked, and a later run that is accepted would carry it into the world
with its own work. Going on from a copy needs a check of everything the copy changed, the earlier
run's files too, before it is put; until there is one, a task starts over.

A run that was cut off before it could end at all (the process was killed, an interrupt) left no
word: its copy is gone on from, so that a write it made and never read back is found there and not
made twice. What it wrote is not delivered on that account. A file the copy held changed when the
run began goes into the world only if the run itself wrote it, or read it back as the write it
still owed; the rest stays in the copy, set aside for a human, and the world keeps what it had.
What judges the run sees the same: while Evaluate runs, the tools look at a view of the copy in
which each of those files is as the world has it. A run is not accepted on a file it would not
deliver.

A task that was cut off after one agent had handed it to another, and that goes on from that
handoff, is the exception: the agent that handed it over had ended its run, so what the task had
written by then counts as this run's own, each file as long as it is still what it was then.

What decides is the Output of the task that was handed in from outside, and nothing below it: a
child system that was accepted has changed the copy, and the world only if its caller is
accepted too.
"""
from __future__ import annotations

import contextvars
import hashlib
import json
import os
import re
import shutil
import tempfile
import unicodedata
from pathlib import Path

from hurm import sandbox
from hurm.tooluse import Scope
from records import Stop, write_atomic

CANDIDATE = contextvars.ContextVar("satec-candidate", default=None)     # the copy the current thread works on
JUDGING = contextvars.ContextVar("satec-judging", default=False)        # Evaluate is running on this thread


def world_of(world: Path) -> Path:
    """The folder a tool acts on now, for a system whose world is WORLD: the copy of the task it is
    working for, or the world itself when nothing in the task can write."""
    held = CANDIDATE.get()
    if held is None or held.real != world:
        return world
    if held.closed:                                # work that went on after its task ended
        raise Stop("the task this work belonged to is over: nothing more is read or written for it")
    return held.view() if JUDGING.get() else held.dir


class judging:
    """While Evaluate runs: the tools see what the task's copy would deliver."""
    def __enter__(self):
        self._token = JUDGING.set(True)
        return self

    def __exit__(self, *exc):
        JUDGING.reset(self._token)
        held = CANDIDATE.get()
        if held is not None and not JUDGING.get():
            held.drop_view()


def wrote(world: Path, path):
    """A write tool of a system whose world is WORLD wrote PATH, or read it back as the write an
    earlier run owed: the task's copy may deliver it."""
    held = CANDIDATE.get()
    if held is not None and held.real == world and not held.closed:
        held.claim(path)


def hand_over(world: Path, run_id: str):
    """The run RUN_ID of a system whose world is WORLD hands its task over: what the task has written
    is kept with the copy, for the case that the task is cut off before it ends."""
    held = CANDIDATE.get()
    if held is not None and held.real == world and not held.closed:
        held.note(run_id)


def write_scopes(system) -> list:
    """Every write scope in SYSTEM and in the systems under it."""
    found = [Scope(t.spec) for t in system.hurm.tooluse.tools.values() if t.kind == "write_file"]
    for child in system.children.values():
        found += write_scopes(child)
    return found


def for_task(system, task_id: str):
    """The candidate world for one task handed to SYSTEM, or None: nothing in the system can write,
    or its caller already works on a copy of this world and the system shares it."""
    held, scopes = CANDIDATE.get(), write_scopes(system)
    if not scopes or (held is not None and held.real == system.hurm.world and not held.closed):
        return None
    return Candidate(system.hurm.world, system.hurm.runtime, task_id, scopes)


def digest(path: Path) -> str:
    """What a file is: what it says and its mode. A file whose mode alone was changed is changed."""
    return hashlib.sha256(path.read_bytes() + b"\0mode %o" % (path.stat().st_mode & 0o7777)).hexdigest()


class Candidate:
    def __init__(self, world: Path, runtime, task_id: str, scopes: list):
        name = re.sub(r"[^A-Za-z0-9._-]", "_", task_id)
        if name != task_id:
            name += "-" + hashlib.sha256(task_id.encode()).hexdigest()[:8]
        self.real, self.runtime, self.task_id, self.scopes = world, runtime, task_id, scopes
        self.home = runtime.dir.parent / "candidates" / name
        self.dir, self.closed, self._token = self.home / "world", False, None
        self.mixed = False                          # a put that failed and could not all be taken back
        self.accepted = []                          # the runs that wrote down "accepted" while this copy was the world
        self.inherited, self.claimed = {}, set()    # what a run cut off had changed in the copy; what this run wrote
        self._view = None                           # the copy as it would be delivered, while Evaluate runs

    def __enter__(self):
        manifest = self.home / "before.json"
        if (self.home / "turned-down").exists():   # the run that worked on it did not end accepted: not gone on from
            self._set_aside("turned-down")
        if not manifest.exists():                  # the first run of this task, or the first since one ended
            shutil.rmtree(self.home, ignore_errors=True)        # a copy that was never finished
            state = sandbox.state_root(self.runtime.dir.parent).resolve()    # a world that holds the state of the
                                                                             # tree: the state is not copied
            shutil.copytree(self.real, self.dir, symlinks=True,
                            ignore=lambda folder, names: [n for n in names if (Path(folder) / n).resolve() == state])
            write_atomic(manifest, json.dumps(self._files(self.real)))
        self.before = json.loads(manifest.read_text())
        try:                                       # a run cut off left these: none of it was checked
            now = self._files(self.dir)
        except Exception:                          # unreadable now: settle finds that, and nothing is put
            now = {}
        self.inherited = {r: d for r, d in now.items() if self.before.get(r) != d}
        self.inherited.update({r: None for r in self.before if r not in now})
        self._token = CANDIDATE.set(self)
        return self

    def claim(self, path):
        """A write tool of this run wrote PATH in the copy, or read it back as the write it owed."""
        if isinstance(path, str) and path:
            self.claimed.add(_name(Path(*Path(path).parts).as_posix()))

    def note(self, run_id: str):
        """Keep which files the task had written, and as what, when RUN_ID handed it over."""
        try:
            now = {r: d for r, d in self._files(self.dir).items() if _name(r) in self.claimed}
        except Exception:                          # unreadable now: settle finds that, and nothing is put
            now = {}
        write_atomic(self.home / "handed-over.json", json.dumps({**self._noted(), run_id: now}))

    def _noted(self) -> dict:
        """By run. The one before is kept: until the Output of the run that hands over now is written, the
        task goes on from there."""
        path = self.home / "handed-over.json"
        return json.loads(path.read_text()) if path.exists() else {}

    def go_on_from(self, run_id: str | None):
        """The task goes on from the handoff RUN_ID made. That run ended, so what the task had written
        by then is the task's own, as it is when nothing is cut off. A file that has changed since is
        not: whoever had the task next was cut off after writing it."""
        for rel, was in self._noted().get(run_id, {}).items():
            if self.inherited.get(rel, was) == was:
                self.claim(rel)

    def owed_by_others(self) -> list:
        """The files a run cut off changed in the copy that this run has not written or read back."""
        return [r for r in self.inherited if _name(r) not in self.claimed]

    def view(self) -> Path:
        """The copy as it would be delivered now: each file a run cut off changed, and this run did
        not claim, is as the world has it (or absent, if the world has none). The copy itself when
        there is no such file."""
        left = self.owed_by_others()
        if not left:
            return self.dir
        if self._view is None:
            view = self.home / "view"
            shutil.rmtree(view, ignore_errors=True)
            shutil.copytree(self.dir, view, symlinks=True)
            for rel in left:
                scope = next((s for s in self.scopes if s.allows(rel)), None)
                there = view / rel
                if there.is_file() or there.is_symlink():
                    there.unlink()
                try:
                    source = scope.resolve(self.real, rel) if scope is not None else None
                except Exception:                  # a path that leads out of the world: nothing of it is seen
                    source = None
                if source is not None and source.is_file():
                    there.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source, there)
            self._view = view
        return self._view

    def drop_view(self):
        if self._view is not None:
            shutil.rmtree(self._view, ignore_errors=True)
            self._view = None

    def _set_aside(self, why: str) -> Path:
        aside = next(p for p in (self.home.with_name(f"{self.home.name}.{why}-{n}") for n in range(1, 10 ** 6))
                     if not p.exists())
        self.home.rename(aside)
        self.runtime.log("set_aside", {"task_id": self.task_id, "kept_at": str(aside / "world")})
        return aside

    def __exit__(self, *exc):
        self.closed = True
        self.drop_view()
        CANDIDATE.reset(self._token)

    def _files(self, root: Path) -> dict:
        """The digest of every file under ROOT that a write scope of the tree covers."""
        return {rel: digest(root / rel) for rel in sorted({r for s in self.scopes for r in s.files(root)})}

    def settle(self, output):
        """Accepted: what changed in the copy is put into the world. Anything else: the world is
        left as it was and the copy stays, set aside for a human to look at. What comes back is why
        what was accepted while the task ran was not delivered (the change could not be put, or the
        task did not end accepted), or None: it was delivered."""
        try:
            after = self._files(self.dir)
        except Exception as failure:               # the copy cannot be read: nothing of it is put anywhere
            after, unread = None, f"the task's copy of the world could not be read ({type(failure).__name__}: {failure})"
        changed = [r for r, d in (after or {}).items() if self.before.get(r) != d]
        gone = [r for r in self.before if r not in after] if after is not None else []
        if output.status != "accepted":
            if changed or gone:
                self.runtime.log("withheld", {"task_id": self.task_id, "status": output.status, "files": changed,
                                              "deleted": gone, "kept_at": str(self.dir)})
            write_atomic(self.home / "turned-down", output.status)         # the next run starts anew, and what
            return f"the task it was part of ended {output.status}"        # was accepted on the way was not
                                                                           # delivered: its records say so
        self.drop_view()
        left = [r for r in changed + gone if r in self.inherited and _name(r) not in self.claimed]
        changed, gone = [r for r in changed if r not in left], [r for r in gone if r not in left]
        problem = unread if after is None else self._put(after, changed, gone)
        if problem:                                # accepted, and not delivered: that is not accepted work
            output.status = "blocked"
            write_atomic(self.home / "turned-down", "not delivered")       # the world it was made for is not there now
            output.detail = problem if self.mixed else f"{problem}; nothing was written to the world"
            output.failed = output.failed + [{"criterion": "delivered", "observation": {"problem": problem}}]
            self.runtime.persist(output)
            self.runtime.record_error({"agent": output.agent, "run": output.run_id, "task": self.task_id,
                                       "status": output.status, "detail": output.detail, "failed": output.failed,
                                       "artifact": output.artifact, "payload": None})
            return problem
        self.runtime.log("delivered", {"task_id": self.task_id, "files": {r: after[r] for r in changed}, "deleted": gone})
        if left:                                   # a run cut off wrote them, and this one did not: kept, not put
            aside = self._set_aside("left-by-a-cut-off-run")
            self.runtime.log("withheld", {"task_id": self.task_id, "status": output.status, "files": left,
                                          "why": "written by an earlier run of the task that was cut off, and not by "
                                                 "the run that was accepted", "kept_at": str(aside / "world")})
        else:
            shutil.rmtree(self.home, ignore_errors=True)
        return None

    def _put(self, after: dict, changed: list, gone: list) -> str | None:
        """Replace each changed file whole and read it back. None when all are in. Otherwise why
        not: every file already replaced is put back as it was (what it said, and its mode), every
        folder made for one is taken away again, and what cannot be put back is named.

        Each file is compared with what it was when the copy was made, the moment before it is
        replaced: one that someone changed since is not written over, and the change is taken
        back. Between that look and the replacing nothing is held, so an edit landing in that
        instant is still lost."""
        from interface import protected

        package_files = [rel for rel in changed + gone
                         if protected(self.runtime, rel, world=self.real)
                         or protected(self.runtime, rel, world=self.dir)]
        if package_files:
            why = "delivery would change protected package files"
            self.runtime.human.freeze({"task": self.task_id, "files": package_files, "why": why})
            return f"{why}: {', '.join(package_files)}"

        was, made, kept, in_hand = {}, [], self.home / "was", None
        try:
            for n, rel in enumerate(changed + gone):
                in_hand = rel
                target = next(s for s in self.scopes if s.allows(rel)).resolve(self.real, rel)   # no link out
                if (digest(target) if target.is_file() else None) != self.before.get(rel):
                    raise OSError(f"the world changed under this task ({rel})")
                if target.is_file():
                    kept.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(target, kept / str(n))          # as it is: what it says, its mode, its times
                back = (target, kept / str(n) if target.is_file() else None)
                if rel in after:
                    for folder in reversed([p for p in target.parents if not p.exists()]):
                        folder.mkdir()
                        made.append(folder)
                    handle, part = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.", suffix=".part")
                    os.close(handle)
                    try:
                        shutil.copy2(self.dir / rel, part)
                        was[rel] = back            # from here on it may have changed: it is one to put back
                        os.replace(part, target)
                    finally:                       # whatever happened, no part of the file stays beside it
                        Path(part).unlink(missing_ok=True)
                    if digest(target) != after[rel]:
                        raise OSError(f"{rel}: what was read back is not what was written")
                else:
                    was[rel] = back
                    target.unlink(missing_ok=True)
        except Exception as failure:
            stuck = []
            for rel, (target, copy) in was.items():
                try:
                    now = digest(target) if target.is_file() else None
                    if now == self.before.get(rel):                    # it never changed: nothing to put back
                        continue
                    if rel != in_hand and now != after.get(rel):       # it was put and read back, and is something
                        stuck.append(f"{rel} (changed by someone else since; left as it is)")     # else now: theirs
                        continue
                    put_back(target, copy)
                except OSError as again:
                    stuck.append(f"{rel} ({again})")
            for folder in reversed(made):          # the deepest first; one that holds something stays, and is named
                try:
                    folder.rmdir()
                except OSError as again:
                    stuck.append(f"the folder {Path(os.path.relpath(folder, self.real)).as_posix()} ({again})")
            problem = str(failure) if "changed under this task" in str(failure) else f"{type(failure).__name__}: {failure}"
            if stuck:
                self.mixed = True
                problem += f"; and could not be put back as it was: {', '.join(stuck)}"
            return problem
        finally:
            shutil.rmtree(kept, ignore_errors=True)
        return None


def _name(rel: str) -> str:
    return unicodedata.normalize("NFC", rel)       # one name, however its accents are stored


def put_back(target: Path, copy: Path | None):
    """TARGET as it was before the change: the COPY made of it then, or, with none, not there."""
    if copy is None:
        target.unlink(missing_ok=True)
        return
    handle, part = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.", suffix=".back")
    os.close(handle)                               # a name of its own: no file of the world is in its way
    try:
        shutil.copy2(copy, part)
        os.replace(part, target)
    finally:
        Path(part).unlink(missing_ok=True)
