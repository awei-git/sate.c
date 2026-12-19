"""The operating system's part of the boundary: what a command the system starts can reach.

The scope checks in toolUse decide what is taken back from a command. They do not stop the
command itself from writing somewhere else, or from reading what it was never given. This does.
A command a tool or an agent run starts is wrapped, and the kernel then refuses it

- every write outside the folders it was given (its copy of the files, a scratch folder);
- every read of the system's state and of its package (the ledger, memory, the cases and
  references that judge the work), of the world when it was handed a copy, and of the usual
  places credentials are kept;
- for a command a tool starts (`run` and `script`, which are `confined`), every read of a file
  but those of its folders (the world or its copy, the script's own folder, a scratch folder) and
  those the programs it runs need: the system's folders, and the folder each program was
  installed under. A link in its copy that leads elsewhere leads, for the command, nowhere, and
  each call that meets one says so in the run's record (`out_of_reach.jsonl`, hurm/tooluse.py);
- the network, unless the command is a model's own client.

Which mechanism does this belongs to the machine the system runs on, not to the package. It is
set where the system is started:

    SATEC_SANDBOX        auto (default) | seatbelt | bwrap | off
    SATEC_SANDBOX_WRITE  more folders an agent run may write under, e.g. its client's own settings
    SATEC_SANDBOX_HIDE   more folders and files no command may read
    SATEC_SANDBOX_READ   more folders a confined command may read, e.g. where its programs keep
                         libraries the system's folders do not hold

`auto` takes what the machine has and can use: sandbox-exec on macOS, bwrap on Linux; with
neither, commands run as before and `backend()` says "none", so that whoever reports a run can say
which was in force. `seatbelt` and `bwrap` insist: without the named mechanism nothing is started.

What it does not do: a command that is not confined (an agent run, the model's own client) may
read the rest of the file system; a confined one may still read the system's folders and its
programs' folders, and learn of a file outside them that is not hidden that it exists, and its
size and times (sandbox-exec cannot start a program with that hidden too; bwrap does not show
it); with no
mechanism in force nothing is held at all. A command that is itself inside a hidden folder cannot
start.
"""
from __future__ import annotations

import functools
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from records import PackageError

CREDENTIALS = (".ssh", ".aws", ".gnupg", ".netrc", ".config/gh", ".config/gcloud", ".azure", ".docker", ".kube",
               ".npmrc", ".pypirc", ".git-credentials", ".bash_history", ".zsh_history")
DEVICES = ("/dev/null", "/dev/zero", "/dev/tty", "/dev/dtracehelper", "/dev/urandom", "/dev/random")
SYSTEM = {"darwin": ("/usr", "/bin", "/sbin", "/System", "/Library", "/private/etc", "/private/var/db/dyld",
                     "/private/var/db/timezone", "/private/var/select", "/dev", "/opt/homebrew",
                     "/Applications/Xcode.app"),
          "linux": ("/usr", "/bin", "/sbin", "/lib", "/lib32", "/lib64", "/etc", "/opt")}
SYSTEM_HIDDEN = {"darwin": ("/Library/Keychains",), "linux": ()}     # inside them, and no program's


@dataclass(frozen=True)
class Limits:
    write: tuple = ()           # folders the command may write under
    hide: tuple = ()            # folders and files it may not read
    show: tuple = ()            # folders inside a hidden one that it reads all the same
    network: bool = False
    confined: bool = False      # it reads nothing but what it writes or is shown, and what its programs need


def listed(variable: str) -> tuple:
    return tuple(Path(p).expanduser() for p in os.environ.get(variable, "").split(os.pathsep) if p)


def credentials() -> tuple:
    """The usual places credentials are kept, and whatever the deployment adds."""
    return tuple(Path.home() / c for c in CREDENTIALS) + listed("SATEC_SANDBOX_HIDE")


def programs(argv: list, path: str | None) -> tuple:
    """The folders the program ARGV starts was installed under, as named on PATH and where that
    leads: a `bin` folder's parent (a Python's library and a virtual environment's settings are
    there), and the interpreter running this."""
    found = [Path(sys.prefix), Path(sys.base_prefix)]
    program = shutil.which(argv[0], path=path) if argv else None
    for p in ([Path(program), Path(os.path.realpath(program))] if program else []):
        up = p.parent.parent if p.parent.name == "bin" else p.parent
        found.append(up if len(up.parts) > 1 else p.parent)         # /bin's parent is everything
    return tuple(dict.fromkeys(found))


def readable(argv: list) -> tuple:
    """Besides its own folders, what a confined command may read."""
    system = SYSTEM.get("darwin" if sys.platform == "darwin" else "linux")
    return tuple(Path(p) for p in system) + programs(argv, os.environ.get("PATH")) + listed("SATEC_SANDBOX_READ")


def out_of_reach(folder, argv: list, limits: Limits) -> dict:
    """The links under FOLDER that lead where a command held to LIMITS may not read (outside every
    folder it is given, or into one that is hidden): each by its name there, with where it leads."""
    if not limits.confined:
        return {}
    real = lambda paths: [Path(os.path.realpath(p)) for p in paths]       # noqa: E731
    open_, hidden = real(limits.write + limits.show + readable(argv)), real(limits.hide)
    inside = lambda p, folders: any(p == f or f in p.parents for f in folders)   # noqa: E731
    found, folder = {}, Path(folder)
    for at, dirs, files in os.walk(folder):
        for name in dirs + files:
            path = Path(at) / name
            if path.is_symlink():
                target = Path(os.path.realpath(path))
                if not inside(target, open_) or inside(target, hidden):
                    found[path.relative_to(folder).as_posix()] = target
    return dict(sorted(found.items()))


def state_root(state_dir: Path) -> Path:
    """The state of the outermost system STATE_DIR belongs to: a child system keeps its own under
    its caller's, and a command of the child may read neither."""
    root = Path(state_dir)
    while root.parent.name == "systems" and (root.parent.parent / "runtime").is_dir():
        root = root.parent.parent
    return root


def backend() -> str:
    """The mechanism in force: seatbelt, bwrap or none."""
    return _backend(os.environ.get("SATEC_SANDBOX", "auto"))


@functools.cache
def _backend(asked: str) -> str:
    if asked == "off":
        return "none"
    if asked not in ("auto", "seatbelt", "bwrap"):
        raise PackageError(f"SATEC_SANDBOX={asked}: one of auto, seatbelt, bwrap, off")
    usable = {"seatbelt": _works(["sandbox-exec", "-p", "(version 1)(allow default)", "/usr/bin/true"]),
              "bwrap": _works(["bwrap", "--ro-bind", "/", "/", "true"])} if asked == "auto" else \
             {asked: _works({"seatbelt": ["sandbox-exec", "-p", "(version 1)(allow default)", "/usr/bin/true"],
                             "bwrap": ["bwrap", "--ro-bind", "/", "/", "true"]}[asked])}
    if asked == "auto":
        return "seatbelt" if sys.platform == "darwin" and usable["seatbelt"] else "bwrap" if usable["bwrap"] else "none"
    if not usable[asked]:
        raise PackageError(f"SATEC_SANDBOX={asked}: it is not on this machine, or cannot be used here")
    return asked


def _works(argv: list) -> bool:
    if shutil.which(argv[0]) is None:
        return False
    try:
        return subprocess.run(argv, capture_output=True, timeout=20).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _links(path) -> list:
    """Every link on the way to PATH, each named by where it really lies."""
    found, at = [], os.path.sep
    for part in Path(os.path.abspath(path)).parts[1:]:
        here = os.path.join(os.path.realpath(at), part)
        if os.path.islink(here):
            found.append(here)
        at = here
    return found


def wrap(argv: list, limits: Limits | None) -> list:
    """ARGV as it is started: inside the mechanism in force, held to LIMITS."""
    how = backend() if limits is not None else "none"
    if how == "none":
        return list(argv)
    real = lambda paths: [os.path.realpath(p) for p in paths]              # noqa: E731  (a link is not a way round)
    links = [link for h in limits.hide for link in _links(h)                # a link on the way to what is hidden,
             if any(Path(w) in Path(link).parents for w in real(limits.write))]    # where the command may write: it too
    system = [] if not limits.confined else real(readable(argv)) if how == "seatbelt" else \
        [str(p) for p in readable(argv)]       # bwrap mounts a folder as named: /lib64 is where programs look
    hide = limits.hide + (tuple(SYSTEM_HIDDEN.get(sys.platform, ())) if limits.confined else ())
    rules = [(p, "system") for p in system] + \
            [(p, "write") for p in real(limits.write)] + [(p, "show") for p in real(limits.show)] + \
            [(p, "hide") for p in real(hide) + (links if how == "seatbelt" else [])]
    rules.sort(key=lambda rule: len(Path(rule[0]).parts))      # the rule for the deeper folder decides; for one
                                                               # folder named twice, the one that hides it
    if how == "seatbelt":
        return ["sandbox-exec", "-p", seatbelt(rules, limits.network, limits.confined), *argv]
    return bwrap(rules, limits.network, limits.confined) + ["--", *argv]


def seatbelt(rules: list, network: bool, confined: bool = False) -> str:
    """The profile for sandbox-exec. Of the rules that match, the last one decides, and a rule that
    names metadata outright decides it over one that names every read. CONFINED: no file is read
    but under a folder of RULES; outside a hidden one, what is there is still known (metadata), as
    a program cannot start without that."""
    q = lambda p: '"' + p.replace("\\", "\\\\").replace('"', '\\"') + '"'  # noqa: E731
    hidden = [p for p, kind in rules if kind == "hide"]
    lines = ["(version 1)", "(allow default)", "(deny file-write*)",
             "(allow file-write* " + " ".join(f"(literal {q(d)})" for d in DEVICES) + ' (regex #"^/dev/fd/"))']
    if confined:
        lines += ["(deny file-read*)", "(allow file-read-metadata)",                # "/": no program starts without
                  "(allow file-read* (literal \"/\") " + " ".join(f"(literal {q(d)})" for d in DEVICES)   # its names
                  + ' (regex #"^/dev/fd/"))']
    for p, kind in rules:                                                  # each rule says both: a folder shown or
        if kind == "system":                                               # what programs need: read, not written
            lines += [f"(allow file-read* (subpath {q(p)}))", f"(allow file-read-metadata (subpath {q(p)}))"]
            continue
        lines += [f"({'allow' if kind == 'write' else 'deny'} file-write* (subpath {q(p)}))",   # hidden inside one
                  f"({'deny' if kind == 'hide' else 'allow'} file-read* (subpath {q(p)}))"]     # written is not written
        if confined:                                                       # the rule that names metadata outright
            lines.append(f"({'deny' if kind == 'hide' else 'allow'} file-read-metadata (subpath {q(p)}))")  # decides it
    for p, kind in rules:                                                  # the way down to what is shown, no more
        if kind not in ("hide", "system"):
            lines += [f"(allow file-read-metadata (literal {q(str(a))}))" for a in Path(p).parents
                      if any(str(a) == h or Path(h) in a.parents for h in hidden)]
    if not network:
        lines.append("(deny network*)")
    return "\n".join(lines)


def bwrap(rules: list, network: bool, confined: bool = False) -> list:
    """The arguments for bwrap. A later mount covers an earlier one. The command sees no process
    but its own and shares no memory with one. A path to hide that does not exist cannot be
    covered: it is left out, and nothing keeps the command from making it where it may write.
    CONFINED: the command's root holds only the folders of RULES, not the machine's."""
    system = [p for p, kind in rules if kind == "system"]
    root = [a for p in system for a in ("--ro-bind-try", p, p)] if confined else ["--ro-bind", "/", "/"]
    args = ["bwrap", "--die-with-parent", "--unshare-pid", "--unshare-ipc", *root, "--dev", "/dev",
            "--proc", "/proc"]
    bound = [Path(p) for p, kind in rules if kind != "hide"]
    for p, kind in rules:
        if kind == "system" or not os.path.exists(p):
            continue
        if confined and kind == "hide" and not any(b == Path(p) or b in Path(p).parents for b in bound):
            continue                                                    # not in its root at all
        if kind == "hide":
            args += ["--tmpfs", p] if os.path.isdir(p) else ["--ro-bind", "/dev/null", p]
        else:
            args += ["--bind" if kind == "write" else "--ro-bind", p, p]
    return args + ([] if network else ["--unshare-net"])
