#!/usr/bin/env python3
import difflib
import json
import os
import shutil
import subprocess
import sys
import tempfile


def out(obj, code):
    sys.stdout.write(json.dumps(obj))
    sys.stdout.write("\n")
    sys.stdout.flush()
    sys.exit(code)


def split_chunks(data):
    """Split a diff into (path, bytes) chunks at 'diff --git ' lines."""
    lines = data.split(b"\n")
    chunks = []
    cur = None
    for i, ln in enumerate(lines):
        if ln.startswith(b"diff --git "):
            if cur is not None:
                chunks.append(cur)
            cur = [ln]
        elif cur is not None:
            cur.append(ln)
    if cur is not None:
        chunks.append(cur)
    res = []
    for c in chunks:
        head = c[0][len(b"diff --git "):].decode("utf-8", "replace")
        path = None
        if head.startswith('"'):
            half = head
        else:
            half = head
        n = len(half)
        if n >= 5 and (n - 5) % 2 == 0:
            p = half[2:2 + (n - 5) // 2]
            if half == "a/" + p + " b/" + p:
                path = p
        if path is None:
            for ln in c[1:]:
                s = ln.decode("utf-8", "replace")
                if s.startswith("+++ b/"):
                    path = s[6:]
                    break
                if s.startswith("--- a/"):
                    path = s[6:]
            if path is None:
                path = half.split(" b/")[-1]
        res.append((path, b"\n".join(c)))
    return res


def git_env(tmp):
    env = dict(os.environ)
    env["GIT_CEILING_DIRECTORIES"] = os.path.dirname(tmp)
    env.pop("GIT_DIR", None)
    env.pop("GIT_WORK_TREE", None)
    return env


def git_apply(cwd, data, check, tmp):
    args = ["git", "apply"] + (["--check"] if check else []) + ["-"]
    r = subprocess.run(args, cwd=cwd, input=data, stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, env=git_env(tmp))
    return r.returncode == 0


def nlines(b):
    return b.count(b"\n") + (1 if b and not b.endswith(b"\n") else 0)


def read(p):
    if os.path.isfile(p):
        with open(p, "rb") as f:
            return f.read()
    return None


def main():
    if len(sys.argv) != 4:
        out({"error": "missing", "what": ""}, 2)
    base, ours, theirs = sys.argv[1:4]
    if not os.path.isdir(base):
        out({"error": "missing", "what": base}, 2)
    if not os.path.isfile(ours):
        out({"error": "missing", "what": ours}, 2)
    if not (os.path.isfile(theirs) or os.path.isdir(theirs)):
        out({"error": "missing", "what": theirs}, 2)
    theirs_is_diff = os.path.isfile(theirs)

    tmp = tempfile.mkdtemp(prefix="conflicts-")
    tmp = os.path.realpath(tmp)
    try:
        roots = {}

        def side(name, arg):
            with open(arg, "rb") as f:
                data = f.read()
            if len(data) == 0:
                return [], None
            chunks = split_chunks(data)
            if not chunks:
                out({"error": "does_not_apply", "diff": arg, "path": ""}, 3)
            work = os.path.join(tmp, name)
            shutil.copytree(base, work, symlinks=True)
            if not git_apply(work, data, True, tmp):
                bad = chunks[0][0]
                for p, c in chunks:
                    if not git_apply(work, c + b"\n", True, tmp):
                        bad = p
                        break
                out({"error": "does_not_apply", "diff": arg, "path": bad}, 3)
            return [p for p, _ in chunks], (work, data)

        o_paths, o_info = side("ours", ours)
        if theirs_is_diff:
            t_paths, t_info = side("theirs", theirs)
        else:
            t_paths, t_info = [], None
        # apply
        o_root = base
        if o_info:
            o_root = o_info[0]
            if not git_apply(o_root, o_info[1], False, tmp):
                out({"error": "does_not_apply", "diff": ours, "path": o_paths[0] if o_paths else ""}, 3)
        if theirs_is_diff:
            t_root = base
            if t_info:
                t_root = t_info[0]
                if not git_apply(t_root, t_info[1], False, tmp):
                    out({"error": "does_not_apply", "diff": theirs, "path": t_paths[0] if t_paths else ""}, 3)
        else:
            t_root = theirs

        if theirs_is_diff:
            paths = sorted(set(o_paths) & set(t_paths))
        else:
            paths = []
            for p in sorted(set(o_paths)):
                if read(os.path.join(theirs, p)) != read(os.path.join(base, p)):
                    paths.append(p)

        compared = []
        conflicts = []
        for p in paths:
            bb = read(os.path.join(base, p))
            ob = read(os.path.join(o_root, p))
            tb = read(os.path.join(t_root, p))
            if any(x is not None and b"\0" in x for x in (bb, ob, tb)):
                continue
            compared.append(p)
            if ob == tb or ob == bb or tb == bb:
                continue
            if ob is None:
                conflicts.append({"path": p, "regions": [[1, 0]]})
                continue
            if tb is None:
                conflicts.append({"path": p, "regions": [[1, nlines(ob)]]})
                continue
            d = os.path.join(tmp, "m")
            os.makedirs(d, exist_ok=True)
            fs = []
            for nm, b in (("o", ob), ("b", bb or b""), ("t", tb)):
                fp = os.path.join(d, nm)
                with open(fp, "wb") as f:
                    f.write(b)
                fs.append(fp)
            r = subprocess.run(["git", "merge-file", "-p", "-L", "ours", "-L", "base", "-L", "theirs",
                                fs[0], fs[1], fs[2]], stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, env=git_env(tmp))
            if r.returncode < 0 or r.returncode > 127:
                continue
            regs = regions(r.stdout, ob)
            if regs:
                conflicts.append({"path": p, "regions": regs})
        compared.sort()
        conflicts.sort(key=lambda c: c["path"])
        if conflicts:
            s = "%d of %d compared paths conflict: %s." % (
                len(conflicts), len(compared), ", ".join(c["path"] for c in conflicts))
        else:
            s = "%d compared paths, no conflicts." % len(compared)
        out({"compared": compared, "conflicts": conflicts, "summary": s}, 0)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def regions(merged, ob):
    ml = merged.split(b"\n")
    if ml and ml[-1] == b"":
        ml.pop()
    view = []
    secs = []  # (view_start, length)
    state = 0
    start = 0
    for ln in ml:
        mk = ln.rstrip(b"\r")
        if state == 0:
            if mk == b"<<<<<<< ours":
                state = 1
                start = len(view)
                continue
            view.append(ln)
        elif state == 1:
            if mk == b"=======":
                secs.append((start, len(view) - start))
                state = 2
                continue
            view.append(ln)
        else:
            if mk == b">>>>>>> theirs":
                state = 0
            continue
    if not secs:
        return []
    ol = ob.split(b"\n")
    if ol and ol[-1] == b"":
        ol.pop()
    sm = difflib.SequenceMatcher(None, ol, view, autojunk=False)
    ops = sm.get_opcodes()

    def f(v):
        for tag, i1, i2, j1, j2 in ops:
            if j1 <= v < j2:
                if tag == "equal":
                    return i1 + (v - j1)
                return i1
        return len(ol)

    res = []
    for vs, ln in secs:
        if ln == 0:
            n = f(vs) + 1
            res.append([n, n - 1])
        else:
            a = f(vs) + 1
            res.append([a, a + ln - 1])
    return res


main()
