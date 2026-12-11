"""Runtime scheduling: a queue of system runs, and a scheduler that works through it.

P2 lists "scheduling and budgets" under Runtime and "scheduling, queues" in the Orchestrator's
Runtime row; it does not say what a queue entry is. Prototype choice: an entry is one run of
one project file, due at a time, optionally repeating. The scheduler is not an agent. It adds
no stage: each entry is an ordinary `System.run()`, and what the run did is in its own stamped
evidence. The queue records only what was scheduled and how it ended.

One run at a time per state directory. A lock names its holder and carries a heartbeat; a lock
whose heartbeat is older than its window belongs to a holder counted as absent (I-12), and the
next tick takes it over and says so.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

from .records import SatecError


class Scheduler:
    def __init__(self, state_dir, clock=time.time, lock_window_s: float = 300.0,
                 max_attempts: int = 2, emit=print):
        self.dir = Path(state_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.path = self.dir / "queue.json"
        self.lock = self.dir / "queue.lock"
        self.clock, self.window, self.max_attempts, self.emit = clock, lock_window_s, max_attempts, emit

    # ------------------------------------------------------------------ the queue

    def entries(self) -> list:
        return json.loads(self.path.read_text()) if self.path.exists() else []

    def _save(self, rows: list):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(rows, indent=2))
        tmp.replace(self.path)

    def submit(self, project, not_before: float | None = None, every_s: float | None = None,
               name: str | None = None) -> dict:
        rows = self.entries()
        row = {"id": f"Q{len(rows) + 1}", "name": name or Path(project).parent.name,
               "project": str(Path(project).resolve()),
               "due": self.clock() if not_before is None else float(not_before),
               "every_s": every_s, "status": "queued", "attempts": 0, "history": []}
        self._save(rows + [row])
        return row

    # ------------------------------------------------------------------ one run at a time

    def _take_lock(self) -> bool:
        now = self.clock()
        if self.lock.exists():
            held = json.loads(self.lock.read_text())
            age = now - held["beat"]
            if age <= self.window:
                self.emit(f"[R] queue: {held['holder']} holds the lock (heartbeat {age:.0f}s "
                          "ago); this tick starts nothing")
                return False
            self.emit(f"[R] queue: the lock holder {held['holder']} has been silent for "
                      f"{age:.0f}s, past the {self.window:g}s window: counted as absent; lock "
                      "taken over")
        self.lock.write_text(json.dumps({"holder": f"pid-{os.getpid()}", "beat": now}))
        return True

    def beat(self):
        if self.lock.exists():
            self.lock.write_text(json.dumps({"holder": f"pid-{os.getpid()}", "beat": self.clock()}))

    # ------------------------------------------------------------------ work

    def tick(self, build) -> list:
        """Run every entry that is due, in order. `build(project_path, state_dir)` returns the
        System to run; the entry's state lives under this directory, by entry name."""
        if not self._take_lock():
            return []
        done = []
        try:
            for row in self.entries():
                if row["status"] not in ("queued", "retry") or row["due"] > self.clock():
                    continue
                row["attempts"] += 1
                started = self.clock()
                try:
                    out = build(row["project"], self.dir / "systems" / row["name"]).run()
                    result = {"status": out.status, "error_class": out.error_class,
                              "run": out.evidence.run_id if out.evidence else None}
                except SatecError as e:
                    result = {"status": "no_output", "error_class": e.error_class, "run": None}
                row["history"].append({"at": started, **result})
                self.beat()
                if result["status"] == "delivered":
                    if row["every_s"]:
                        row.update(status="queued", attempts=0, due=started + float(row["every_s"]))
                    else:
                        row["status"] = "done"
                elif result["status"] == "hibernated":
                    row["status"] = "queued"            # asleep: the next tick wakes it
                elif row["attempts"] < self.max_attempts:
                    row["status"] = "retry"
                else:
                    row["status"] = "failed"            # reported; not retried forever
                self.emit(f"[R] queue: {row['id']} {row['name']} -> {result['status']}"
                          + (f" ({result['error_class']})" if result["error_class"] else "")
                          + f"; now {row['status']}")
                rows = self.entries()
                rows[[r["id"] for r in rows].index(row["id"])] = row
                self._save(rows)
                done.append(row)
        finally:
            self.lock.unlink(missing_ok=True)
        return done
