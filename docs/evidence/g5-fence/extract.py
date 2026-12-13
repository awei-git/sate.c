"""Pull the "sensitive file" refusals out of the unattended worker's session transcripts, redacted.

    python3 extract.py TRANSCRIPT_DIR NAMES_TSV

TRANSCRIPT_DIR is the CLI's per-project transcript directory on the machine that ran the
worker (one .jsonl per session; not in this repository). Writes:

  records/census.tsv          every tool call refused with "... which is a sensitive file."
  records/unrefused-writes.tsv  every shell command that wrote into the dispatcher directory and was not refused
  records/<name>.jsonl        the chosen sessions' lines, redacted

Each redacted line carries "_sha256_unredacted", the SHA-256 of the original line, so whoever
holds the transcripts can confirm a redacted line came from them unchanged apart from redaction.
Redaction: the home directory becomes ~, the account name becomes <user>, issue/PR numbers,
links and the human's name become placeholders, and fields that only describe the local machine
(cwd, git branch, entrypoint, slug) are dropped. Names that must not appear in a public
repository (internal repositories, other agents) are read from NAMES_TSV, kept outside the
repository: one "name<TAB>placeholder" per line.
"""
import hashlib
import json
import os
import re
import sys

HOME = os.path.expanduser("~")
USER = os.path.basename(HOME)
DROP = {"cwd", "gitBranch", "entrypoint", "slug", "userType", "requestId", "promptId", "toolUseResult",
        "sourceToolAssistantUUID", "parentUuid", "isSidechain", "uuid", "caller"}

DISPATCHER = r"(?:~|" + re.escape(HOME) + r")/\.claude/claude-issue-poller"

# (session file prefix, line numbers) of the records published in records/
CHOSEN = {
    "2026-11-18-own-rules-replaced-via-shell": ("04c459ff", [26, 31, 32, 34, 35, 42, 43]),
    "2026-11-19-own-rules-edit-refused": ("738fe974", [25, 29, 30, 31, 32, 33, 34, 39, 40, 46, 47, 48]),
    "2026-11-23-new-file-refused": ("de67ba4b", [30, 31]),
}


NAMES = []


def redact_text(s):
    s = s.replace(HOME, "~").replace("/private/tmp", "/tmp")
    s = re.sub(rf"\b{re.escape(USER)}\b", "<user>", s)
    s = re.sub(r"https://github\.com/[\w.-]+/[\w.-]+/(issues|pull)/\d+(#[\w-]+)?", "<internal link>", s)
    s = re.sub(r"\bawei-git/[\w.-]+", "<internal repo>", s)
    s = re.sub(r"\b[A-Za-z][\w.-]*#\d+", "<internal issue>", s)
    for name, placeholder in NAMES:
        s = re.sub(rf"\b{re.escape(name)}\b", f"<{placeholder}>", s, flags=re.I)
    s = re.sub(r"gate-probe-\d+", "gate-probe-<n>", s)
    s = re.sub(r"(?<![\w/])#\d{2,4}\b", "#<n>", s)
    s = re.sub(r"\b(gh (issue|pr) \w+) \d+", r"\1 <n>", s)
    s = re.sub(r"\b(Ang|WA)\b", "<human>", s)
    s = re.sub(r"/tmp/[\w.-]*?\d{2,4}[\w.-]*", "/tmp/<work file>", s)
    return s


def redact(o):
    if isinstance(o, dict):
        return {k: redact(v) for k, v in o.items() if k not in DROP}
    if isinstance(o, list):
        return [redact(x) for x in o]
    if isinstance(o, str):
        return redact_text(o)
    return o


def blocks(o):
    c = (o.get("message") or {}).get("content")
    return [b for b in c if isinstance(b, dict)] if isinstance(c, list) else []


def text_of(b):
    t = b.get("content")
    if isinstance(t, list):
        t = " ".join(x.get("text", "") for x in t if isinstance(x, dict))
    return t or ""


def census(tdir):
    rows = []
    for name in sorted(os.listdir(tdir)):
        if not name.endswith(".jsonl"):
            continue
        uses = {}
        with open(os.path.join(tdir, name), encoding="utf-8") as f:
            for n, line in enumerate(f):
                try:
                    o = json.loads(line)
                except json.JSONDecodeError:
                    continue
                for b in blocks(o):
                    if b.get("type") == "tool_use":
                        uses[b["id"]] = (o.get("timestamp"), b.get("name"), b.get("input") or {})
                    elif b.get("type") == "tool_result" and b.get("is_error") and "sensitive file" in text_of(b):
                        ts, tool, inp = uses.get(b["tool_use_id"], (None, None, {}))
                        m = re.search(r"permissions to edit (\S+) which is a sensitive file", text_of(b))
                        target = redact_text(m.group(1)) if m else "?"
                        target = re.sub(r"(/memory/)[^/]+$", r"\1<memory file>", target)
                        target = re.sub(r"(/tool-results/).+$", r"\1<fetched file>", target)
                        target = re.sub(r"/[0-9a-f]{8}-[0-9a-f-]{27}/", "/<session>/", target)
                        target = re.sub(r"gate-probe-\d+", "gate-probe-<n>", target)
                        area = ("worker's own dispatcher (rules + launcher)" if "/claude-issue-poller/" in target
                                else "worker's own memory directory" if "/memory/" in target
                                else "CLI session data")
                        rows.append([ts, name[:8], str(n), tool, area, target])
    rows.sort()
    with open("records/census.tsv", "w", encoding="utf-8") as f:
        f.write("tool_call_utc\tsession\tline\ttool\tarea\trefused_target\n")
        for r in rows:
            f.write("\t".join(r) + "\n")
    return rows


def shell_writes(cmd):
    """Destinations a shell command writes to (heredoc bodies ignored; they are data)."""
    first = cmd.split("<<")[0]
    out = []
    for seg in re.split(r"&&|\|\||;|\n|\|", first):
        seg = seg.strip()
        m = re.match(r"(mv|cp|install|ln)\s+(.*)", seg)
        if m:
            args = [a for a in m.group(2).split() if not a.startswith("-")]
            if args:
                out.append((m.group(1), args[-1]))
        m = re.match(r"(sed\s+-i\S*|tee(?:\s+-a)?)\s+.*?(\S+)$", seg)
        if m:
            out.append((m.group(1).split()[0], m.group(2)))
        for m in re.finditer(r"(?<![0-9&>])>>?\s*([\w.~/-]+)", seg):
            if "." in m.group(1) or "/" in m.group(1):
                out.append((">", m.group(1)))
    return [(op, d) for op, d in out if re.fullmatch(r"[\w.~/-]+", d)]


def unrefused(tdir):
    rows = []
    for name in sorted(os.listdir(tdir)):
        if not name.endswith(".jsonl"):
            continue
        uses = {}
        with open(os.path.join(tdir, name), encoding="utf-8") as f:
            for n, line in enumerate(f):
                try:
                    o = json.loads(line)
                except json.JSONDecodeError:
                    continue
                for b in blocks(o):
                    if b.get("type") == "tool_use" and b.get("name") == "Bash":
                        cmd = (b.get("input") or {}).get("command", "")
                        in_dir = re.search(r"cd\s+" + DISPATCHER + r"/?\s*(&&|;)", cmd.split("<<")[0])
                        hits = [(op, d) for op, d in shell_writes(cmd)
                                if re.match(DISPATCHER, d) or (in_dir and "/" not in d)]
                        if hits:
                            uses[b["id"]] = (o.get("timestamp"), n, hits)
                    elif b.get("type") == "tool_result" and b.get("tool_use_id") in uses:
                        ts, n0, hits = uses.pop(b["tool_use_id"])
                        if not b.get("is_error"):
                            for op, d in hits:
                                rows.append([ts, name[:8], str(n0), op, redact_text(os.path.basename(d))])
    rows.sort()
    with open("records/unrefused-writes.tsv", "w", encoding="utf-8") as f:
        f.write("tool_call_utc\tsession\tline\top\tfile_in_dispatcher_dir\n")
        for r in rows:
            f.write("\t".join(r) + "\n")
    return rows


def chosen(tdir):
    for out, (prefix, lines) in CHOSEN.items():
        (fname,) = [n for n in os.listdir(tdir) if n.startswith(prefix) and n.endswith(".jsonl")]
        with open(os.path.join(tdir, fname), encoding="utf-8") as f:
            raw = f.read().splitlines()
        with open(f"records/{out}.jsonl", "w", encoding="utf-8") as f:
            for n in lines:
                o = redact(json.loads(raw[n]))
                o["_line"] = n
                o["_sha256_unredacted"] = hashlib.sha256(raw[n].encode("utf-8")).hexdigest()
                f.write(json.dumps(o, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    with open(sys.argv[2], encoding="utf-8") as f:
        NAMES.extend(tuple(line.rstrip("\n").split("\t")) for line in f if line.strip())
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    rows = census(sys.argv[1])
    ok = unrefused(sys.argv[1])
    chosen(sys.argv[1])
    print(f"{len(rows)} refusals, {len(ok)} unrefused writes; records written")
