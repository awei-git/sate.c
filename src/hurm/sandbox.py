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
  those the programs it runs need: the system's folders (`SYSTEM`), and of the place each program
  was installed under its own folder and the library beside it (`programs`), never the root or a
  folder that holds the user's home. The keychains are hidden from it outright, whatever else
  names a folder inside them, and on macOS it reaches none of the services that hand out what they
  hold. A link in its copy that leads
  elsewhere leads, for the command, nowhere, and each call that meets one says so in the run's
  record (`out_of_reach.jsonl`, hurm/tooluse.py);
- the network, unless the command is a model's own client, and then, where the machine names a gate,
  all of it but that one port;
- having it done by a program that is not held. On macOS it opens no application, sends none an
  event, and connects to no socket file outside the folders it may write but the one names are
  looked up through. On Linux the usual places such programs listen are hidden from it (SERVICES).

Which mechanism does this belongs to the machine the system runs on, not to the package. It is
set where the system is started:

    SATEC_SANDBOX        auto (default) | seatbelt | bwrap | off
    SATEC_SANDBOX_WRITE  more folders an agent run may write under, e.g. its client's own settings
    SATEC_SANDBOX_HIDE   more folders and files no command may read
    SATEC_SANDBOX_GATE   a port of this machine: the only one a model's client reaches (hurm/gate.py)
    SATEC_SANDBOX_READ   more folders a confined command may read, e.g. where its programs keep
                         libraries the system's folders do not hold; and that an agent run and a model's
                         client read inside a hidden one

`auto` takes what the machine has and can use: sandbox-exec on macOS, bwrap on Linux; with
neither, commands run as before and `backend()` says "none", so that whoever reports a run can say
which was in force. `seatbelt` and `bwrap` insist: without the named mechanism nothing is started.

What it does not do: a command that is not confined (an agent run, the model's own client) may
read the rest of the file system, and on Linux reach a program that listens on a socket file
somewhere else in it; with no mechanism in force nothing is held at all. A command
that is itself inside a hidden folder cannot start, but for an agent run or a client in one that only
SATEC_SANDBOX_HIDE names: it reads the place it is installed in. A confined one may still read the system's
folders whole (on Linux `/etc` and `/opt`, on macOS `/opt/homebrew` among them), and what it is
not given it may still partly learn of:

- under sandbox-exec, of any path outside a hidden folder, that it is there, whether a file or a
  folder, and its size and times (a program cannot start with that refused too); and the names in
  `/`. The names in any other folder it is not given it cannot list; the names in a folder it is
  given it can, a hidden one inside among them;
- under bwrap, nothing outside the folders it is given, which alone are in its root; inside them,
  a hidden folder is there and empty, and a hidden file is there and empty (an empty device), where
  under sandbox-exec neither is there at all. A folder bwrap is given by a name that is a link is
  in its root by that name, and what is hidden where the link leads is hidden there too.
"""
from __future__ import annotations

import functools
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, replace
from pathlib import Path

from records import PackageError

CREDENTIALS = (".ssh", ".aws", ".gnupg", ".netrc", ".config/gh", ".config/gcloud", ".azure", ".docker", ".kube",
               ".npmrc", ".pypirc", ".git-credentials", ".bash_history", ".zsh_history")
DEVICES = ("/dev/null", "/dev/zero", "/dev/tty", "/dev/dtracehelper", "/dev/urandom", "/dev/random")
SYSTEM = {"darwin": ("/usr", "/bin", "/sbin", "/System", "/Library/Frameworks", "/Library/Developer",
                     "/Library/Apple", "/Library/Preferences", "/private/etc", "/private/var/db/dyld",
                     "/private/var/db/timezone", "/private/var/select", "/dev", "/opt/homebrew",
                     "/Applications/Xcode.app"),
          "linux": ("/usr", "/bin", "/sbin", "/lib", "/lib32", "/lib64", "/etc", "/opt")}
SYSTEM_HIDDEN = {"darwin": ("/Library/Keychains", "~/Library/Keychains"), "linux": ()}   # no program's
SERVICES = ("/run/user", "/run/dbus", "/run/docker.sock", "/run/podman", "/run/containerd", "/run/crio", "/run/libvirt",
            "/run/incus", "/var/lib/incus", "/var/lib/lxd", "/var/snap/lxd/common/lxd")      # they start what they are asked to
HIDING = ("hide", "seal")       # a seal hides what it names whatever else names a folder inside it
NAMES = "/private/var/run/mDNSResponder"         # the socket file names are looked up through on macOS
KEYCHAIN = ("com.apple.SecurityServer", "com.apple.securityd", "com.apple.securityd.xpc",   # what hands out a
            "com.apple.security.keychaind", "com.apple.trustd.agent")                       # keychain's secrets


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


def shown(written: tuple = ()) -> tuple:
    """What an agent run or a model's client reads though it lies in a hidden folder: what the deployment names, and where the
    client keeps its settings, but for the folders in WRITTEN, which the command may write."""
    return tuple(p for p in listed("SATEC_SANDBOX_READ") + listed("SATEC_SANDBOX_WRITE") if p not in written)


def services() -> tuple:
    """Where, on Linux, programs listen that start another for whoever may write to their socket file: the
    user's session and its terminals, and containers. bwrap cannot refuse the connection, so the place is hidden,
    unless it is, or lies in, a folder the command was given to write."""
    docker = os.environ.get("DOCKER_HOST", "")
    named = [os.environ.get("XDG_RUNTIME_DIR"), docker.removeprefix("unix://") if docker.startswith("unix://") else None,
             os.path.join(os.environ.get("TMUX_TMPDIR") or "/tmp", f"tmux-{os.getuid()}")]
    shared = ("/tmp", "/var/tmp", tempfile.gettempdir(), *SYSTEM["linux"])      # some machines name one of these: it holds much else
    return SERVICES + tuple(p for p in named if p and os.path.isabs(p) and not too_wide(p) and not any(_in(s, [p]) for s in shared))


def gate() -> int | None:
    """The one port a command with the network reaches, or None: it has the whole network."""
    named = os.environ.get("SATEC_SANDBOX_GATE")
    if not named:
        return None
    if not (named.isascii() and named.isdigit() and 1024 <= int(named) <= 65535):
        raise PackageError(f"SATEC_SANDBOX_GATE={named}: a port of this machine, from 1024 to 65535")
    if backend() == "none":
        raise PackageError(f"SATEC_SANDBOX_GATE={named}: no sandbox mechanism is in force, so nothing would hold a "
                           "command to it")
    return int(named)


def way_out(limits) -> int | None:
    """The port hurm/gate.py has to take a command held to LIMITS to; under sandbox-exec it gets there itself."""
    return gate() if limits is not None and limits.network and backend() == "bwrap" else None


def too_wide(path) -> bool:
    """PATH, granted to be read, would grant the root or the user's home with all it holds."""
    real, home = Path(os.path.realpath(path)), Path(os.path.realpath(Path.home()))
    return real == Path(real.anchor) or real == home or real in home.parents


def programs(argv: list, path: str | None) -> tuple:
    """What the program ARGV starts needs of the place it was installed under, as named on PATH and
    where that leads: its own folder and, for a `bin` folder, the `lib` and `lib64` beside it and a
    virtual environment's `pyvenv.cfg` (a Python's library and its settings), never the rest of
    that place, nor a folder that holds the user's home."""
    found = []
    program = shutil.which(argv[0], path=path) if argv else None
    for p in ([Path(program), Path(os.path.realpath(program))] if program else []):
        found.append(p.parent)
        if p.parent.name == "bin" and not too_wide(p.parent.parent):      # ~/bin is not a prefix
            found += [p.parent.parent / name for name in ("lib", "lib64", "pyvenv.cfg")]
    return tuple(f for f in dict.fromkeys(found) if not too_wide(f))


def readable(argv: list) -> tuple:
    """Besides its own folders, what a confined command may read."""
    system = SYSTEM.get("darwin" if sys.platform == "darwin" else "linux")
    more = listed("SATEC_SANDBOX_READ")
    for p in more:
        if too_wide(p):
            raise PackageError(f"SATEC_SANDBOX_READ: {p} is the root or holds the home folder; name the folders "
                               "a program needs")
    return tuple(Path(p) for p in system) + programs(argv, os.environ.get("PATH")) + tuple(more)


def hidden_too() -> tuple:
    """What a confined command may not read though it lies where it reads, nor though a deeper
    folder inside it is granted: the keychains."""
    return tuple(Path(p).expanduser() for p in SYSTEM_HIDDEN.get(sys.platform, ()))


def out_of_reach(folder, argv: list, limits: Limits) -> dict:
    """The links under FOLDER that lead where a command held to LIMITS may not read: each by its
    name there, with where it leads in the end (through relative links and links to links, to a
    file or a folder, or to nothing). It is decided by the rules the command is started with, under
    the mechanism in force, so that what is written down is what the command meets. A link in a
    folder a link leads to is not looked into: the command meets it there only if it may read that
    folder, and the mechanism then holds where that link leads as it holds any other path."""
    if not limits.confined:
        return {}
    how = backend()
    rules = _rules(argv, limits, "seatbelt" if how == "none" else how)
    table = mounts(rules, True) if how == "bwrap" else None
    found, folder = {}, Path(folder)
    for at, dirs, files in os.walk(folder):
        for name in dirs + files:
            path = Path(at) / name
            if path.is_symlink():
                target = Path(os.path.realpath(path))
                if not (seen(Path(os.path.realpath(at)) / name, table) if table else reads(target, rules)):
                    found[path.relative_to(folder).as_posix()] = target
    return dict(sorted(found.items()))


def reads(path: Path, rules: list) -> bool:
    """Whether a confined command held to RULES reads PATH (named where it really lies) under
    sandbox-exec, which judges a path where it really lies: a seal decides, then the rule for the
    deepest folder it lies in, and for one folder named twice the one that hides it."""
    kind = None
    for p, k in rules:
        at = Path(os.path.realpath(p))
        if path == at or at in path.parents:
            kind = k
    return kind not in (None, *HIDING)


def seen(path: Path, table: list) -> bool:
    """Whether a command bwrap starts with the mounts of TABLE reads PATH, named as the command
    names it. Each step is taken in the command's own root, as the kernel takes it there: in the
    folder mounted last that holds it, and a link where it lies there leads on from that step."""
    todo, at, hops = list(Path(path).parts[1:]), Path("/"), 0
    while todo:
        part = todo.pop(0)
        if part in ("", "."):
            continue
        if part == "..":
            at = at.parent
            continue
        here, i = at / part, _holding(at / part, table)
        if any(here in where.parents for where, _, _ in table[0 if i is None else i + 1:]):
            at = here                                       # a folder bwrap made on the way to a mount
            continue
        if i is None or table[i][2] == "hide":
            return False
        where, what, _ = table[i]
        host = what / here.relative_to(where)
        if os.path.islink(host):
            hops += 1
            link = os.readlink(host)
            if hops > 40:
                return False
            if os.path.isabs(link):
                at = Path("/")
            todo = [p for p in Path(link).parts if p != os.path.sep] + todo
            continue
        if not os.path.lexists(host):
            return False
        at = here
    i = _holding(at, table)
    return i is not None and table[i][2] != "hide"


def _holding(path: Path, table: list):
    """The mount of TABLE that holds PATH: the last of those it lies in, as a later one covers."""
    for i in reversed(range(len(table))):
        if path == table[i][0] or table[i][0] in path.parents:
            return i
    return None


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


def wrap(argv: list, limits: Limits | None, through: list = ()) -> list:
    """ARGV as it is started: inside the mechanism in force, held to LIMITS, by way of THROUGH (hurm/gate.py)."""
    how = backend() if limits is not None else "none"
    if how == "none":
        if limits is not None:
            gate()                                   # it is named and nothing would hold ARGV to it: ARGV is not started
        return list(argv)
    if not limits.confined:
        limits = replace(limits, show=(*limits.show, *_startable(argv, through, limits)))
    rules, network = _rules(argv, limits, how), limits.network and (gate() or True)
    if how == "seatbelt":
        return ["sandbox-exec", "-p", seatbelt(rules, network, limits.confined), *argv]
    return bwrap(rules, network, limits.confined) + ["--", *through, *argv]


def _startable(argv: list, through: list, limits: Limits) -> tuple:
    """The places of the programs about to be started that lie in what is hidden: they are read, or nothing could start. That
    is ARGV's own in what the deployment hides (SATEC_SANDBOX_HIDE), as a client lies in the user's home; in what the system
    hides itself nothing is given back but the two files of THROUGH, which are the engine's."""
    theirs = listed("SATEC_SANDBOX_HIDE")
    kept = [*limits.write, *(h for h in limits.hide if h not in theirs)]
    ours = (*programs(through, None), Path(__file__).with_name("gate.py")) if through else ()
    return tuple(p for p in programs(argv, os.environ.get("PATH")) if _in(p, theirs) and not _in(p, kept)) + tuple(
        p for p in ours if _in(p, limits.hide) and not _in(p, limits.write))


def _in(path, folders) -> bool:
    real = Path(os.path.realpath(path))
    return any(real == f or f in real.parents for f in (Path(os.path.realpath(f)) for f in folders))


def _rules(argv: list, limits: Limits, how: str) -> list:
    """The folders of LIMITS, each with what the command may do there, the shallowest first."""
    real = lambda paths: [os.path.realpath(p) for p in paths]              # noqa: E731  (a link is not a way round)
    links = [link for h in limits.hide for link in _links(h)                # a link on the way to what is hidden,
             if any(Path(w) in Path(link).parents for w in real(limits.write))]    # where the command may write: it too
    asked = real(p for p in services() if not _in(p, limits.write)) if how == "bwrap" else []     # else a rule says it
    system = [] if not limits.confined else real(readable(argv)) if how == "seatbelt" else \
        [str(p) for p in readable(argv)]       # bwrap mounts a folder as named: /lib64 is where programs look
    rules = [(p, "system") for p in system] + \
            [(p, "write") for p in real(limits.write)] + [(p, "show") for p in real(limits.show)] + \
            [(p, "hide") for p in real(limits.hide) + asked + (links if how == "seatbelt" else [])]
    for p, kind in rules:
        if kind != "hide" and Path(p) == Path(Path(p).anchor):
            raise PackageError("a command may not be given the root to read or write: name the folders")
    rules.sort(key=lambda rule: len(Path(rule[0]).parts))      # the rule for the deeper folder decides; for one
    seals = [(p, "seal") for p in real(hidden_too())] if limits.confined else []    # folder named twice, the one
    return rules + seals                                       # that hides it; and a seal, last, over every one


def seatbelt(rules: list, network: bool | int, confined: bool = False) -> str:
    """The profile for sandbox-exec. Of the rules that match, the last one decides, and a rule that
    names metadata outright decides it over one that names every read. CONFINED: no file is read
    but under a folder of RULES; outside a hidden one, what is there is still known (metadata), as
    a program cannot start without that. NETWORK: all of it, none, or one port of this machine."""
    q = lambda p: '"' + p.replace("\\", "\\\\").replace('"', '\\"') + '"'  # noqa: E731
    hidden = [p for p, kind in rules if kind == "hide"]
    seals, rules = [p for p, kind in rules if kind == "seal"], [r for r in rules if r[1] != "seal"]
    lines = ["(version 1)", "(allow default)", "(deny file-write*)",
             "(allow file-write* " + " ".join(f"(literal {q(d)})" for d in DEVICES) + ' (regex #"^/dev/fd/"))']
    if confined:
        lines += ["(deny file-read*)", "(allow file-read-metadata)",                # "/": no program starts without
                  "(allow file-read* (literal \"/\") " + " ".join(f"(literal {q(d)})" for d in DEVICES)   # its names
                  + ' (regex #"^/dev/fd/"))',
                  "(deny mach-lookup " + " ".join(f"(global-name {q(n)})" for n in KEYCHAIN) + ")"]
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
    for p in seals:                                                        # last, so that no rule decides after it
        lines += [f"(deny file-write* (subpath {q(p)}))", f"(deny file-read* (subpath {q(p)}))",
                  f"(deny file-read-metadata (subpath {q(p)}))"]
    lines += ["(deny lsopen)", "(deny appleevent-send)"]                   # what it asks to be opened is not held
    if network is True:
        lines += ["(deny network-outbound (remote unix-socket))",           # nor is what listens on a socket file
                  f"(allow network-outbound (remote unix-socket (path-literal {q(NAMES)})))"]
    else:
        lines.append("(deny network*)")
    if network not in (True, False):
        lines += [f'(allow network-outbound (remote ip "localhost:{network}"))']
        lines += [f"(allow network-{way} (local unix-socket (subpath {q(p)})))" for p, kind in rules if kind == "write"
                  for way in ("bind", "inbound")]
    if network is not False:                         # but a socket file of its own; one in a folder in there that is not its own, not
        lines += [f"({'allow' if kind == 'write' else 'deny'} network-outbound (remote unix-socket (subpath {q(p)})))"
                  for p, kind in rules if kind != "system"]
    return "\n".join(lines)


def bwrap(rules: list, network: bool | int, confined: bool = False) -> list:
    """The arguments for bwrap. A later mount covers an earlier one. The command sees no process
    but its own and shares no memory with one. A path to hide that does not exist cannot be
    covered: it is left out, and nothing keeps the command from making it where it may write.
    CONFINED: the command's root holds only the folders of RULES, not the machine's. NETWORK: all of it,
    or one of the command's own with nothing on it, where hurm/gate.py opens the one port there is."""
    args = ["bwrap", "--die-with-parent", "--unshare-pid", "--unshare-ipc"]
    for where, what, kind in mounts(rules, confined):
        if kind == "dev":
            args += [f"--{where.name}", str(where)]
        elif kind == "hide":
            args += ["--tmpfs", str(where)] if what is None else ["--ro-bind", "/dev/null", str(where)]
        else:
            flag = {"system": "--ro-bind-try" if confined else "--ro-bind", "write": "--bind"}.get(kind, "--ro-bind")
            args += [flag, str(what), str(where)]
    return args + ([] if network is True else ["--unshare-net"])


def mounts(rules: list, confined: bool) -> list:
    """What bwrap puts where in the command's root, in order: (where, what, kind), a hidden one's
    what being None for a folder (an empty one) and /dev/null for a file. What is hidden is hidden
    where it lies and under every folder mounted by a name that leads to where it lies."""
    system = [Path(p) for p, kind in rules if kind == "system"]
    table = [(p, p, "system") for p in system] if confined else [(Path("/"), Path("/"), "system")]
    table += [(Path("/dev"), Path("/dev"), "dev"), (Path("/proc"), Path("/proc"), "dev")]
    named = [(Path(p), Path(os.path.realpath(p))) for p, kind in rules if kind not in HIDING]
    for p, kind in rules:
        if kind == "system" or not os.path.exists(p):
            continue
        p = Path(p)
        if kind not in HIDING:
            table.append((p, p, kind))
            continue
        where = [(p, p)] if not confined or any(b == p or b in p.parents for b, _ in named) else []   # in its root
        where += [(b / p.relative_to(real), p) for b, real in named if b != real and (p == real or real in p.parents)]
        where += [(b, real) for b, real in named if kind == "seal" and p in real.parents]   # granted inside a seal
        table += [(w, None if real.is_dir() else Path("/dev/null"), "hide") for w, real in dict.fromkeys(where)]
    return table
