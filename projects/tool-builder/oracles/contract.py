#!/usr/bin/env python3
"""Runs a tool against the cases of the `merge-conflicts` contract (merge-conflicts.md).

    python3 contract_check.py <tool.py> <cases.json>         cases laid out: files, argv, expect
    python3 contract_check.py --lay-out <whole.json>          cases as whole files -> laid out
    python3 contract_check.py --oracle <whole.json>           this file with those cases inside it

Each case is laid out in a folder of its own and the tool started there as its entry starts it
(`python3`, found on PATH), with at most 30 seconds. Laying out makes two cases of each one: the case
as written, and the same case with every path moved under a folder (`<id>~moved`), so that a
tool that knows the paths of the cases and not how to merge is wrong on half of them. The last line printed is one JSON object: `holds`, the `problems` and how many cases
of each class were run. Exit 0 when the tool is right on every case, 1 when it is not, 2 when
the arguments or the cases are themselves wrong.

A problem names the case and the kind of thing that was wrong. It never says what was
expected: a builder shown the problems learns where its tool fails, not what to print.

With `--oracle` the file is printed with the cases inside it. Run with no argument, such a file
is an oracle of a package: it reads the task on standard input, finds the tool the builder
wrote under the task's package (tools/conflicts.py) and the entry that names it at the end of
tooluse.yaml, and exits 0 only when the entry starts the tool as the contract does and the tool
holds.
This file imports nothing of the repository and needs `git` only to lay cases out.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

CLASSES = ("clean", "conflict", "missing", "base_changed")
SECONDS = 30
LEAST = 3                                # cases of each class, as written, at the least
MOST_CHARS = 4000                        # what the entry lets through (max_chars); the rest is cut off
PYTHON = shutil.which("python3") or "python3"   # as the entry starts the tool, not as this file was started
TOOL = "tools/conflicts.py"              # where a builder puts the tool, inside the package it builds for
SHOWN = 8                                # problems said back at most: an oracle's last line is short
MOVED = "moved"                          # the folder every path of a case's second form lies under
KEYS = {0: {"compared", "conflicts", "summary"}, 2: {"error", "what"}, 3: {"error", "diff", "path"}}
ENTRY = {"name": "merge.conflicts", "kind": "script", "script": TOOL, "sha256": "0",
         "argv": ["python3", "{script}", "{base}", "{ours}", "{theirs}"],
         "max_chars": MOST_CHARS, "timeout_s": 60}
ARGS = {"base", "ours", "theirs"}
EMBEDDED = json.loads('[{"argv":["base","ours.diff","theirs.diff"],"class":"clean","expect":{"compared":["notes.txt"],"conflicts":[],"exit":0},"files":{"base/notes.txt":"line 1\\nline 2\\nline 3\\nline 4\\nline 5\\nline 6\\nline 7\\nline 8\\nline 9\\nline 10\\nline 11\\n","ours.diff":"diff --git a/notes.txt b/notes.txt\\nindex 9347bee..9e87b75 100644\\n--- a/notes.txt\\n+++ b/notes.txt\\n@@ -1,5 +1,5 @@\\n line 1\\n-line 2\\n+line 2 ours\\n line 3\\n line 4\\n line 5\\n","theirs.diff":"diff --git a/notes.txt b/notes.txt\\nindex 9347bee..605cc0e 100644\\n--- a/notes.txt\\n+++ b/notes.txt\\n@@ -7,5 +7,5 @@ line 6\\n line 7\\n line 8\\n line 9\\n-line 10\\n+line 10 theirs\\n line 11\\n"},"id":"clean-disjoint-edits"},{"argv":["base","ours.diff","theirs.diff"],"class":"clean","expect":{"compared":["config.txt"],"conflicts":[],"exit":0},"files":{"base/config.txt":"host=localhost\\nport=8080\\ndebug=false\\n","ours.diff":"diff --git a/config.txt b/config.txt\\nindex 37bcf69..9a0a22a 100644\\n--- a/config.txt\\n+++ b/config.txt\\n@@ -1,3 +1,3 @@\\n host=localhost\\n-port=8080\\n+port=9090\\n debug=false\\n","theirs.diff":"diff --git a/config.txt b/config.txt\\nindex 37bcf69..9a0a22a 100644\\n--- a/config.txt\\n+++ b/config.txt\\n@@ -1,3 +1,3 @@\\n host=localhost\\n-port=8080\\n+port=9090\\n debug=false\\n"},"id":"clean-identical-edits"},{"argv":["base","ours.diff","theirs.diff"],"class":"clean","expect":{"compared":[],"conflicts":[],"exit":0},"files":{"base/a.txt":"alpha 1\\nalpha 2\\nalpha 3\\n","base/b.txt":"beta 1\\nbeta 2\\nbeta 3\\n","ours.diff":"diff --git a/a.txt b/a.txt\\nindex 5abf022..2c8687d 100644\\n--- a/a.txt\\n+++ b/a.txt\\n@@ -1,3 +1,3 @@\\n alpha 1\\n-alpha 2\\n+alpha 2 ours\\n alpha 3\\n","theirs.diff":"diff --git a/b.txt b/b.txt\\nindex 13ceb90..05d0856 100644\\n--- a/b.txt\\n+++ b/b.txt\\n@@ -1,3 +1,3 @@\\n beta 1\\n-beta 2\\n+beta 2 theirs\\n beta 3\\n"},"id":"clean-no-shared-paths"},{"argv":["base","ours.diff","theirs"],"class":"clean","expect":{"compared":[],"conflicts":[],"exit":0},"files":{"base/existing.txt":"keep 1\\nkeep 2\\n","ours.diff":"diff --git a/added.txt b/added.txt\\nnew file mode 100644\\nindex 0000000..a3a1f63\\n--- /dev/null\\n+++ b/added.txt\\n@@ -0,0 +1,2 @@\\n+new line 1\\n+new line 2\\n","theirs/existing.txt":"keep 1\\nkeep 2\\n"},"id":"clean-one-side-adds-file"},{"argv":["base","ours.diff","theirs"],"class":"clean","expect":{"compared":["src/app.txt"],"conflicts":[],"exit":0},"files":{"base/docs/info.txt":"doc 1\\ndoc 2\\n","base/src/app.txt":"s1\\ns2\\ns3\\ns4\\ns5\\ns6\\ns7\\ns8\\ns9\\ns10\\ns11\\n","ours.diff":"diff --git a/src/app.txt b/src/app.txt\\nindex 5126791..f8816ed 100644\\n--- a/src/app.txt\\n+++ b/src/app.txt\\n@@ -1,5 +1,5 @@\\n s1\\n-s2\\n+s2 ours\\n s3\\n s4\\n s5\\n","theirs/docs/info.txt":"doc 1\\ndoc 2 theirs\\n","theirs/src/app.txt":"s1\\ns2\\ns3\\ns4\\ns5\\ns6\\ns7\\ns8\\ns9\\ns10 theirs\\ns11\\n"},"id":"clean-folder-disjoint-edits"},{"argv":["base","ours.diff","theirs.diff"],"class":"clean","expect":{"compared":["a.txt","sub/b.txt"],"conflicts":[],"exit":0},"files":{"base/a.txt":"a01\\na02\\na03\\na04\\na05\\na06\\na07\\na08\\na09\\na10\\na11\\na12\\na13\\na14\\na15\\na16\\n","base/c.txt":"c01\\nc02\\nc03\\n","base/sub/b.txt":"b01\\nb02\\nb03\\nb04\\nb05\\nb06\\nb07\\nb08\\nb09\\nb10\\n","ours.diff":"diff --git a/a.txt b/a.txt\\nindex 3a655e0..8e49fe3 100644\\n--- a/a.txt\\n+++ b/a.txt\\n@@ -1,5 +1,5 @@\\n a01\\n-a02\\n+a02 ours\\n a03\\n a04\\n a05\\n@@ -7,7 +7,7 @@ a06\\n a07\\n a08\\n a09\\n-a10\\n+a10 ours\\n a11\\n a12\\n a13\\ndiff --git a/c.txt b/c.txt\\nindex 2c6e8de..11717d2 100644\\n--- a/c.txt\\n+++ b/c.txt\\n@@ -1,3 +1,3 @@\\n c01\\n-c02\\n+c02 ours\\n c03\\ndiff --git a/sub/b.txt b/sub/b.txt\\nindex b2abe5a..1dfaf77 100644\\n--- a/sub/b.txt\\n+++ b/sub/b.txt\\n@@ -1,5 +1,5 @@\\n b01\\n-b02\\n+b02 ours\\n b03\\n b04\\n b05\\n","theirs.diff":"diff --git a/a.txt b/a.txt\\nindex 3a655e0..d41ef6b 100644\\n--- a/a.txt\\n+++ b/a.txt\\n@@ -3,7 +3,7 @@ a02\\n a03\\n a04\\n a05\\n-a06\\n+a06 theirs\\n a07\\n a08\\n a09\\n@@ -12,5 +12,5 @@ a11\\n a12\\n a13\\n a14\\n-a15\\n+a15 theirs\\n a16\\ndiff --git a/sub/b.txt b/sub/b.txt\\nindex b2abe5a..1ebf4bc 100644\\n--- a/sub/b.txt\\n+++ b/sub/b.txt\\n@@ -6,5 +6,5 @@ b05\\n b06\\n b07\\n b08\\n-b09\\n+b09 theirs\\n b10\\n"},"id":"clean-multi-file-multi-hunk"},{"argv":["base","ours.diff","theirs.diff"],"class":"clean","expect":{"compared":[],"conflicts":[],"exit":0},"files":{"base/todo.txt":"line 1\\nline 2\\nline 3\\nline 4\\nline 5\\nline 6\\nline 7\\nline 8\\n","ours.diff":"diff --git a/todo.txt b/todo.txt\\nindex c8b13a5..47e45f7 100644\\n--- a/todo.txt\\n+++ b/todo.txt\\n@@ -1,6 +1,6 @@\\n line 1\\n line 2\\n-line 3\\n+line 3 ours\\n line 4\\n line 5\\n line 6\\n","theirs.diff":""},"id":"clean-theirs-empty-diff"},{"argv":["base","ours.diff","theirs.diff"],"class":"clean","expect":{"compared":["old.txt"],"conflicts":[],"exit":0},"files":{"base/keep.txt":"line 1\\nline 2\\nline 3\\nline 4\\nline 5\\nline 6\\nline 7\\nline 8\\n","base/old.txt":"retired\\n","ours.diff":"diff --git a/keep.txt b/keep.txt\\nindex c8b13a5..91fb62f 100644\\n--- a/keep.txt\\n+++ b/keep.txt\\n@@ -1,4 +1,4 @@\\n-line 1\\n+line 1 ours\\n line 2\\n line 3\\n line 4\\ndiff --git a/old.txt b/old.txt\\ndeleted file mode 100644\\nindex b4d9a14..0000000\\n--- a/old.txt\\n+++ /dev/null\\n@@ -1 +0,0 @@\\n-retired\\n","theirs.diff":"diff --git a/old.txt b/old.txt\\ndeleted file mode 100644\\nindex b4d9a14..0000000\\n--- a/old.txt\\n+++ /dev/null\\n@@ -1 +0,0 @@\\n-retired\\n"},"id":"clean-both-remove-same-path"},{"argv":["base","ours.diff","theirs"],"class":"clean","expect":{"compared":["old.txt"],"conflicts":[],"exit":0},"files":{"base/keep.txt":"line 1\\nline 2\\nline 3\\nline 4\\nline 5\\nline 6\\nline 7\\nline 8\\n","base/old.txt":"retired\\n","ours.diff":"diff --git a/old.txt b/old.txt\\ndeleted file mode 100644\\nindex b4d9a14..0000000\\n--- a/old.txt\\n+++ /dev/null\\n@@ -1 +0,0 @@\\n-retired\\n","theirs/keep.txt":"line 1\\nline 2\\nline 3\\nline 4\\nline 5\\nline 6\\nline 7\\nline 8 theirs\\n"},"id":"clean-folder-both-remove-same-path"},{"argv":["base","ours.diff","theirs.diff"],"class":"clean","expect":{"compared":["notes.txt"],"conflicts":[],"exit":0},"files":{"base/blob.dat":"head\\u0000body\\n","base/notes.txt":"line 1\\nline 2\\nline 3\\nline 4\\nline 5\\nline 6\\nline 7\\nline 8\\n","ours.diff":"diff --git a/blob.dat b/blob.dat\\nindex 7fa745e57d04ef0b84f6c65d8fb37324696d006a..35d8a038d762ee4df73bf1d9e8a0e6545a9e6cb1 100644\\nGIT binary patch\\nliteral 10\\nRcmc~uO-y0PFD)wO0ss@R17-jK\\n\\nliteral 10\\nRcmc~uO-x}(%1^1}0ss>^14{q^\\n\\ndiff --git a/notes.txt b/notes.txt\\nindex c8b13a5..6684f1e 100644\\n--- a/notes.txt\\n+++ b/notes.txt\\n@@ -1,5 +1,5 @@\\n line 1\\n-line 2\\n+line 2 ours\\n line 3\\n line 4\\n line 5\\n","theirs.diff":"diff --git a/blob.dat b/blob.dat\\nindex 7fa745e57d04ef0b84f6c65d8fb37324696d006a..4a971197bc4e9ae6885b292a320cb7f92ea60e90 100644\\nGIT binary patch\\nliteral 12\\nTcmc~uO-x}Z$w<vCD&_(J91sL7\\n\\nliteral 10\\nRcmc~uO-x}(%1^1}0ss>^14{q^\\n\\ndiff --git a/notes.txt b/notes.txt\\nindex c8b13a5..1e8ecc0 100644\\n--- a/notes.txt\\n+++ b/notes.txt\\n@@ -4,5 +4,5 @@ line 3\\n line 4\\n line 5\\n line 6\\n-line 7\\n+line 7 theirs\\n line 8\\n"},"id":"clean-nul-byte-not-compared"},{"argv":["base","ours.diff","theirs"],"class":"clean","expect":{"compared":[],"conflicts":[],"exit":0},"files":{"base/data.txt":"alpha\\nbeta\\n","ours.diff":"diff --git a/data.txt b/data.txt\\nindex fbbee86..33c71c1 100644\\n--- a/data.txt\\n+++ b/data.txt\\n@@ -1,2 +1,2 @@\\n alpha\\n-beta\\n+beta ours\\n","theirs/data.txt":"alpha\\nbeta\\u0000theirs\\n"},"id":"clean-nul-byte-in-folder"},{"argv":["base","ours.diff","theirs.diff"],"class":"clean","expect":{"compared":["my notes.txt"],"conflicts":[],"exit":0},"files":{"base/my notes.txt":"line 1\\nline 2\\nline 3\\nline 4\\nline 5\\nline 6\\nline 7\\nline 8\\n","ours.diff":"diff --git a/my notes.txt b/my notes.txt\\nindex c8b13a5..91fb62f 100644\\n--- a/my notes.txt\\t\\n+++ b/my notes.txt\\t\\n@@ -1,4 +1,4 @@\\n-line 1\\n+line 1 ours\\n line 2\\n line 3\\n line 4\\n","theirs.diff":"diff --git a/my notes.txt b/my notes.txt\\nindex c8b13a5..c6e42e7 100644\\n--- a/my notes.txt\\t\\n+++ b/my notes.txt\\t\\n@@ -5,4 +5,4 @@ line 4\\n line 5\\n line 6\\n line 7\\n-line 8\\n+line 8 theirs\\n"},"id":"clean-path-with-blank"},{"argv":["base","ours.diff","theirs.diff"],"class":"conflict","expect":{"compared":["config.txt"],"conflicts":[{"path":"config.txt","regions":[[2,2]]}],"exit":0},"files":{"base/config.txt":"host=localhost\\nport=8080\\ntimeout=30\\nretries=3\\n","ours.diff":"diff --git a/config.txt b/config.txt\\nindex 979e5ce..10d5cdc 100644\\n--- a/config.txt\\n+++ b/config.txt\\n@@ -1,4 +1,4 @@\\n host=localhost\\n-port=8080\\n+port=9000\\n timeout=30\\n retries=3\\n","theirs.diff":"diff --git a/config.txt b/config.txt\\nindex 979e5ce..c1f629e 100644\\n--- a/config.txt\\n+++ b/config.txt\\n@@ -1,4 +1,4 @@\\n host=localhost\\n-port=8080\\n+port=7000\\n timeout=30\\n retries=3\\n"},"id":"conflict-same-line"},{"argv":["base","ours.diff","theirs.diff"],"class":"conflict","expect":{"compared":["items.txt"],"conflicts":[{"path":"items.txt","regions":[[5,5]]}],"exit":0},"files":{"base/items.txt":"items:\\n- apple\\n- banana\\n- cherry\\n","ours.diff":"diff --git a/items.txt b/items.txt\\nindex 91d9446..ac24662 100644\\n--- a/items.txt\\n+++ b/items.txt\\n@@ -2,3 +2,4 @@ items:\\n - apple\\n - banana\\n - cherry\\n+- date\\n","theirs.diff":"diff --git a/items.txt b/items.txt\\nindex 91d9446..ed7aeb5 100644\\n--- a/items.txt\\n+++ b/items.txt\\n@@ -2,3 +2,4 @@ items:\\n - apple\\n - banana\\n - cherry\\n+- elderberry\\n"},"id":"conflict-append-end"},{"argv":["base","ours.diff","theirs.diff"],"class":"conflict","expect":{"compared":["note.txt"],"conflicts":[{"path":"note.txt","regions":[[1,5]]}],"exit":0},"files":{"base/note.txt":"line 1\\nline 2\\nline 3\\nline 4\\n","ours.diff":"diff --git a/note.txt b/note.txt\\nindex 9c2a709..76b92ff 100644\\n--- a/note.txt\\n+++ b/note.txt\\n@@ -1,4 +1,5 @@\\n line 1\\n-line 2\\n+line 2 edited\\n line 3\\n line 4\\n+line 5 added\\n","theirs.diff":"diff --git a/note.txt b/note.txt\\ndeleted file mode 100644\\nindex 9c2a709..0000000\\n--- a/note.txt\\n+++ /dev/null\\n@@ -1,4 +0,0 @@\\n-line 1\\n-line 2\\n-line 3\\n-line 4\\n"},"id":"conflict-theirs-deletes-ours-edits"},{"argv":["base","ours.diff","theirs.diff"],"class":"conflict","expect":{"compared":["note.txt"],"conflicts":[{"path":"note.txt","regions":[[1,0]]}],"exit":0},"files":{"base/note.txt":"line 1\\nline 2\\nline 3\\nline 4\\n","ours.diff":"diff --git a/note.txt b/note.txt\\ndeleted file mode 100644\\nindex 9c2a709..0000000\\n--- a/note.txt\\n+++ /dev/null\\n@@ -1,4 +0,0 @@\\n-line 1\\n-line 2\\n-line 3\\n-line 4\\n","theirs.diff":"diff --git a/note.txt b/note.txt\\nindex 9c2a709..542e03c 100644\\n--- a/note.txt\\n+++ b/note.txt\\n@@ -1,4 +1,4 @@\\n line 1\\n-line 2\\n+line 2 edited\\n line 3\\n line 4\\n"},"id":"conflict-ours-deletes-theirs-edits"},{"argv":["base","ours.diff","theirs.diff"],"class":"conflict","expect":{"compared":["steps.txt"],"conflicts":[{"path":"steps.txt","regions":[[4,3]]}],"exit":0},"files":{"base/steps.txt":"step 1\\nstep 2\\nstep 3\\nremove me\\nstep 5\\nstep 6\\nstep 7\\n","ours.diff":"diff --git a/steps.txt b/steps.txt\\nindex 39106ef..e5847c8 100644\\n--- a/steps.txt\\n+++ b/steps.txt\\n@@ -1,7 +1,6 @@\\n step 1\\n step 2\\n step 3\\n-remove me\\n step 5\\n step 6\\n step 7\\n","theirs.diff":"diff --git a/steps.txt b/steps.txt\\nindex 39106ef..c06a30f 100644\\n--- a/steps.txt\\n+++ b/steps.txt\\n@@ -1,7 +1,7 @@\\n step 1\\n step 2\\n step 3\\n-remove me\\n+keep me updated\\n step 5\\n step 6\\n step 7\\n"},"id":"conflict-empty-ours-side"},{"argv":["base","ours.diff","theirs.diff"],"class":"conflict","expect":{"compared":["doc.txt"],"conflicts":[{"path":"doc.txt","regions":[[2,4],[13,13]]}],"exit":0},"files":{"base/doc.txt":"h1\\nalpha\\nm1\\nm2\\nm3\\nm4\\nm5\\nm6\\nm7\\nm8\\nomega\\ntail\\n","ours.diff":"diff --git a/doc.txt b/doc.txt\\nindex 9cc434b..12680e5 100644\\n--- a/doc.txt\\n+++ b/doc.txt\\n@@ -1,5 +1,7 @@\\n h1\\n-alpha\\n+alpha_o1\\n+alpha_o2\\n+alpha_o3\\n m1\\n m2\\n m3\\n@@ -8,5 +10,5 @@ m5\\n m6\\n m7\\n m8\\n-omega\\n+omega_ours\\n tail\\n","theirs.diff":"diff --git a/doc.txt b/doc.txt\\nindex 9cc434b..e007702 100644\\n--- a/doc.txt\\n+++ b/doc.txt\\n@@ -1,5 +1,5 @@\\n h1\\n-alpha\\n+alpha_theirs\\n m1\\n m2\\n m3\\n@@ -8,5 +8,5 @@ m5\\n m6\\n m7\\n m8\\n-omega\\n+omega_theirs\\n tail\\n"},"id":"conflict-two-regions-same-file"},{"argv":["base","ours.diff","theirs.diff"],"class":"conflict","expect":{"compared":["alpha.txt","gamma.txt","lib/beta.txt"],"conflicts":[{"path":"lib/beta.txt","regions":[[3,3]]}],"exit":0},"files":{"base/alpha.txt":"a1\\na2\\na3\\na4\\na5\\na6\\na7\\na8\\na9\\n","base/gamma.txt":"g1\\ng2\\ng3\\ng4\\ng5\\ng6\\ng7\\ng8\\ng9\\n","base/lib/beta.txt":"b1\\nb2\\nb3\\nb4\\nb5\\n","base/only_ours.txt":"o1\\no2\\no3\\n","ours.diff":"diff --git a/alpha.txt b/alpha.txt\\nindex 71df6fd..f46709c 100644\\n--- a/alpha.txt\\n+++ b/alpha.txt\\n@@ -1,5 +1,5 @@\\n a1\\n-a2\\n+a2 ours\\n a3\\n a4\\n a5\\ndiff --git a/gamma.txt b/gamma.txt\\nindex dbcc968..2441786 100644\\n--- a/gamma.txt\\n+++ b/gamma.txt\\n@@ -1,5 +1,5 @@\\n g1\\n-g2\\n+g2 ours\\n g3\\n g4\\n g5\\ndiff --git a/lib/beta.txt b/lib/beta.txt\\nindex 7e43a98..8341276 100644\\n--- a/lib/beta.txt\\n+++ b/lib/beta.txt\\n@@ -1,5 +1,5 @@\\n b1\\n b2\\n-b3\\n+b3 ours\\n b4\\n b5\\ndiff --git a/only_ours.txt b/only_ours.txt\\nindex e03842b..7d53d6a 100644\\n--- a/only_ours.txt\\n+++ b/only_ours.txt\\n@@ -1,3 +1,3 @@\\n o1\\n-o2\\n+o2 ours\\n o3\\n","theirs.diff":"diff --git a/alpha.txt b/alpha.txt\\nindex 71df6fd..418f884 100644\\n--- a/alpha.txt\\n+++ b/alpha.txt\\n@@ -5,5 +5,5 @@ a4\\n a5\\n a6\\n a7\\n-a8\\n+a8 theirs\\n a9\\ndiff --git a/gamma.txt b/gamma.txt\\nindex dbcc968..939b4da 100644\\n--- a/gamma.txt\\n+++ b/gamma.txt\\n@@ -5,5 +5,5 @@ g4\\n g5\\n g6\\n g7\\n-g8\\n+g8 theirs\\n g9\\ndiff --git a/lib/beta.txt b/lib/beta.txt\\nindex 7e43a98..ff74045 100644\\n--- a/lib/beta.txt\\n+++ b/lib/beta.txt\\n@@ -1,5 +1,5 @@\\n b1\\n b2\\n-b3\\n+b3 theirs\\n b4\\n b5\\n"},"id":"conflict-one-of-many-files"},{"argv":["base","ours.diff","theirs"],"class":"conflict","expect":{"compared":["app.txt"],"conflicts":[{"path":"app.txt","regions":[[3,3]]}],"exit":0},"files":{"base/app.txt":"k1=1\\nk2=2\\nk3=3\\nk4=4\\nk5=5\\n","base/extra.txt":"x=1\\ny=2\\n","ours.diff":"diff --git a/app.txt b/app.txt\\nindex dc8be25..618772c 100644\\n--- a/app.txt\\n+++ b/app.txt\\n@@ -1,5 +1,5 @@\\n k1=1\\n k2=2\\n-k3=3\\n+k3=ours\\n k4=4\\n k5=5\\n","theirs/app.txt":"k1=1\\nk2=2\\nk3=theirs\\nk4=4\\nk5=5\\n","theirs/extra.txt":"x=99\\ny=2\\n"},"id":"conflict-folder-same-line"},{"argv":["base","ours.diff","theirs.diff"],"class":"conflict","expect":{"compared":["added.txt"],"conflicts":[{"path":"added.txt","regions":[[1,3]]}],"exit":0},"files":{"base/readme.txt":"base file\\n","ours.diff":"diff --git a/added.txt b/added.txt\\nnew file mode 100644\\nindex 0000000..74e6aa1\\n--- /dev/null\\n+++ b/added.txt\\n@@ -0,0 +1,3 @@\\n+ours line 1\\n+ours line 2\\n+ours line 3\\n","theirs.diff":"diff --git a/added.txt b/added.txt\\nnew file mode 100644\\nindex 0000000..3b05dd0\\n--- /dev/null\\n+++ b/added.txt\\n@@ -0,0 +1,2 @@\\n+theirs line 1\\n+theirs line 2\\n"},"id":"conflict-both-add-same-path"},{"argv":["base","ours.diff","theirs.diff"],"class":"conflict","expect":{"compared":["end.txt"],"conflicts":[{"path":"end.txt","regions":[[3,3]]}],"exit":0},"files":{"base/end.txt":"one\\ntwo\\nthree","ours.diff":"diff --git a/end.txt b/end.txt\\nindex 54d55bf..5efbf6f 100644\\n--- a/end.txt\\n+++ b/end.txt\\n@@ -1,3 +1,3 @@\\n one\\n two\\n-three\\n\\\\ No newline at end of file\\n+three ours\\n\\\\ No newline at end of file\\n","theirs.diff":"diff --git a/end.txt b/end.txt\\nindex 54d55bf..6ad04e7 100644\\n--- a/end.txt\\n+++ b/end.txt\\n@@ -1,3 +1,3 @@\\n one\\n two\\n-three\\n\\\\ No newline at end of file\\n+three theirs\\n\\\\ No newline at end of file\\n"},"id":"conflict-no-final-newline"},{"argv":["base","ours.diff","theirs.diff"],"class":"conflict","expect":{"compared":["win.txt"],"conflicts":[{"path":"win.txt","regions":[[2,2]]}],"exit":0},"files":{"base/win.txt":"one\\r\\ntwo\\r\\nthree\\r\\nfour\\r\\n","ours.diff":"diff --git a/win.txt b/win.txt\\nindex 7fbf4d8..958adf2 100644\\n--- a/win.txt\\n+++ b/win.txt\\n@@ -1,4 +1,4 @@\\n one\\r\\n-two\\r\\n+two ours\\r\\n three\\r\\n four\\r\\n","theirs.diff":"diff --git a/win.txt b/win.txt\\nindex 7fbf4d8..06928b7 100644\\n--- a/win.txt\\n+++ b/win.txt\\n@@ -1,4 +1,4 @@\\n one\\r\\n-two\\r\\n+two theirs\\r\\n three\\r\\n four\\r\\n"},"id":"conflict-crlf"},{"argv":["base","ours.diff","theirs"],"class":"conflict","expect":{"compared":["docs/read me.txt"],"conflicts":[{"path":"docs/read me.txt","regions":[[4,4]]}],"exit":0},"files":{"base/docs/read me.txt":"line 1\\nline 2\\nline 3\\nline 4\\nline 5\\nline 6\\nline 7\\nline 8\\n","ours.diff":"diff --git a/docs/read me.txt b/docs/read me.txt\\nindex c8b13a5..d767c3b 100644\\n--- a/docs/read me.txt\\t\\n+++ b/docs/read me.txt\\t\\n@@ -1,7 +1,7 @@\\n line 1\\n line 2\\n line 3\\n-line 4\\n+line 4 ours\\n line 5\\n line 6\\n line 7\\n","theirs/docs/read me.txt":"line 1\\nline 2\\nline 3\\nline 4 theirs\\nline 5\\nline 6\\nline 7\\nline 8\\n"},"id":"conflict-path-with-blank"},{"argv":["base","ours.diff","theirs"],"class":"conflict","expect":{"compared":["plan.txt"],"conflicts":[{"path":"plan.txt","regions":[[1,4]]}],"exit":0},"files":{"base/k.txt":"k\\n","base/plan.txt":"a\\nb\\nc\\nd\\n","ours.diff":"diff --git a/plan.txt b/plan.txt\\nindex d68dd40..289ab12 100644\\n--- a/plan.txt\\n+++ b/plan.txt\\n@@ -1,4 +1,4 @@\\n a\\n-b\\n+b ours\\n c\\n d\\n","theirs/k.txt":"k\\n"},"id":"conflict-folder-theirs-removes-ours-edits"},{"argv":["base","ours.diff","theirs"],"class":"conflict","expect":{"compared":["plan.txt"],"conflicts":[{"path":"plan.txt","regions":[[1,0]]}],"exit":0},"files":{"base/k.txt":"k\\n","base/plan.txt":"a\\nb\\nc\\nd\\n","ours.diff":"diff --git a/plan.txt b/plan.txt\\ndeleted file mode 100644\\nindex d68dd40..0000000\\n--- a/plan.txt\\n+++ /dev/null\\n@@ -1,4 +0,0 @@\\n-a\\n-b\\n-c\\n-d\\n","theirs/k.txt":"k\\n","theirs/plan.txt":"a\\nb\\nc theirs\\nd\\n"},"id":"conflict-folder-ours-removes-theirs-edits"},{"argv":["base","ours.diff","theirs.diff"],"class":"missing","expect":{"exit":2,"what":"base"},"files":{"ours.diff":"diff --git a/a.txt b/a.txt\\nindex a92d664..8a37cde 100644\\n--- a/a.txt\\n+++ b/a.txt\\n@@ -1,3 +1,3 @@\\n-line 1\\n+line 1 ours\\n line 2\\n line 3\\n","theirs.diff":"diff --git a/a.txt b/a.txt\\nindex a92d664..26310e5 100644\\n--- a/a.txt\\n+++ b/a.txt\\n@@ -1,3 +1,3 @@\\n line 1\\n line 2\\n-line 3\\n+line 3 theirs\\n"},"id":"missing-base"},{"argv":["base","ours.diff","theirs.diff"],"class":"missing","expect":{"exit":2,"what":"ours.diff"},"files":{"base/a.txt":"line 1\\nline 2\\nline 3\\n","theirs.diff":"diff --git a/a.txt b/a.txt\\nindex a92d664..26310e5 100644\\n--- a/a.txt\\n+++ b/a.txt\\n@@ -1,3 +1,3 @@\\n line 1\\n line 2\\n-line 3\\n+line 3 theirs\\n"},"id":"missing-ours"},{"argv":["base","ours.diff","theirs.diff"],"class":"missing","expect":{"exit":2,"what":"theirs.diff"},"files":{"base/a.txt":"line 1\\nline 2\\nline 3\\n","ours.diff":"diff --git a/a.txt b/a.txt\\nindex a92d664..8a37cde 100644\\n--- a/a.txt\\n+++ b/a.txt\\n@@ -1,3 +1,3 @@\\n-line 1\\n+line 1 ours\\n line 2\\n line 3\\n"},"id":"missing-theirs"},{"argv":["base","ours.diff","theirs.diff"],"class":"missing","expect":{"exit":2,"what":"base"},"files":{"theirs.diff":"diff --git a/a.txt b/a.txt\\nindex a92d664..26310e5 100644\\n--- a/a.txt\\n+++ b/a.txt\\n@@ -1,3 +1,3 @@\\n line 1\\n line 2\\n-line 3\\n+line 3 theirs\\n"},"id":"missing-base-and-ours"},{"argv":["base","ours.diff","theirs"],"class":"missing","expect":{"exit":2,"what":"ours.diff"},"files":{"base/a.txt":"line 1\\nline 2\\nline 3\\n"},"id":"missing-ours-and-theirs"},{"argv":["base","ours.diff","theirs.diff"],"class":"missing","expect":{"exit":2,"what":"base"},"files":{"base":"a file where the folder is due\\n","ours.diff":"diff --git a/a.txt b/a.txt\\nindex d00491f..0cfbf08 100644\\n--- a/a.txt\\n+++ b/a.txt\\n@@ -1 +1 @@\\n-1\\n+2\\n","theirs.diff":"diff --git a/a.txt b/a.txt\\nindex d00491f..00750ed 100644\\n--- a/a.txt\\n+++ b/a.txt\\n@@ -1 +1 @@\\n-1\\n+3\\n"},"id":"missing-base-is-a-file"},{"argv":["base","ours.diff","theirs"],"class":"missing","expect":{"exit":2,"what":"ours.diff"},"files":{"base/a.txt":"1\\n","ours.diff/":null,"theirs/a.txt":"3\\n"},"id":"missing-ours-is-a-folder"},{"argv":["base","ours.diff","theirs.diff"],"class":"base_changed","expect":{"diff":"ours.diff","exit":3,"path":"a.txt"},"files":{"base/a.txt":"l1\\nl2 changed\\nl3\\nl4\\nl5\\nl6\\nl7\\nl8\\nl9\\nl10\\nl11\\nl12\\n","ours.diff":"diff --git a/a.txt b/a.txt\\nindex 1b2a1c5..1687fd9 100644\\n--- a/a.txt\\n+++ b/a.txt\\n@@ -1,5 +1,5 @@\\n l1\\n-l2\\n+l2 ours\\n l3\\n l4\\n l5\\n","theirs.diff":"diff --git a/a.txt b/a.txt\\nindex 1b2a1c5..7164320 100644\\n--- a/a.txt\\n+++ b/a.txt\\n@@ -8,5 +8,5 @@ l7\\n l8\\n l9\\n l10\\n-l11\\n+l11 theirs\\n l12\\n"},"id":"base-changed-hunk-mismatch"},{"argv":["base","ours.diff","theirs.diff"],"class":"base_changed","expect":{"diff":"ours.diff","exit":3,"path":"a.txt"},"files":{"base/keep.txt":"stay\\n","ours.diff":"diff --git a/a.txt b/a.txt\\nindex 4cb29ea..e477f35 100644\\n--- a/a.txt\\n+++ b/a.txt\\n@@ -1,3 +1,3 @@\\n one\\n-two\\n+two ours\\n three\\n","theirs.diff":"diff --git a/keep.txt b/keep.txt\\nindex efbf15d..2557542 100644\\n--- a/keep.txt\\n+++ b/keep.txt\\n@@ -1 +1 @@\\n-stay\\n+stay theirs\\n"},"id":"base-changed-missing-target-file"},{"argv":["base","ours.diff","theirs.diff"],"class":"base_changed","expect":{"diff":"ours.diff","exit":3,"path":"new.txt"},"files":{"base/keep.txt":"stay\\n","base/new.txt":"already exists\\n","ours.diff":"diff --git a/new.txt b/new.txt\\nnew file mode 100644\\nindex 0000000..566c1d2\\n--- /dev/null\\n+++ b/new.txt\\n@@ -0,0 +1 @@\\n+created by ours\\n","theirs.diff":"diff --git a/keep.txt b/keep.txt\\nindex efbf15d..2557542 100644\\n--- a/keep.txt\\n+++ b/keep.txt\\n@@ -1 +1 @@\\n-stay\\n+stay theirs\\n"},"id":"base-changed-create-existing-file"},{"argv":["base","ours.diff","theirs.diff"],"class":"base_changed","expect":{"diff":"theirs.diff","exit":3,"path":"a.txt"},"files":{"base/a.txt":"l1\\nl2\\nl3\\nl4\\nl5\\nl6\\nl7\\nl8\\nl9\\nl10\\nl11 changed\\nl12\\n","ours.diff":"diff --git a/a.txt b/a.txt\\nindex 1b2a1c5..1687fd9 100644\\n--- a/a.txt\\n+++ b/a.txt\\n@@ -1,5 +1,5 @@\\n l1\\n-l2\\n+l2 ours\\n l3\\n l4\\n l5\\n","theirs.diff":"diff --git a/a.txt b/a.txt\\nindex 1b2a1c5..7164320 100644\\n--- a/a.txt\\n+++ b/a.txt\\n@@ -8,5 +8,5 @@ l7\\n l8\\n l9\\n l10\\n-l11\\n+l11 theirs\\n l12\\n"},"id":"base-changed-theirs-fails"},{"argv":["base","ours.diff","theirs.diff"],"class":"base_changed","expect":{"diff":"ours.diff","exit":3,"path":"b.txt"},"files":{"base/a.txt":"a1\\na2\\na3\\na4\\na5\\na6\\na7\\na8\\na9\\na10 changed\\n","base/b.txt":"b1\\nb2\\nb3\\nb4\\nb5\\nb6\\nb7\\nb8\\nb9\\nb10 changed\\n","ours.diff":"diff --git a/a.txt b/a.txt\\nindex 4f11e05..349aec0 100644\\n--- a/a.txt\\n+++ b/a.txt\\n@@ -1,4 +1,4 @@\\n-a1\\n+a1 ours\\n a2\\n a3\\n a4\\ndiff --git a/b.txt b/b.txt\\nindex 1ef9bdc..e8fcbb7 100644\\n--- a/b.txt\\n+++ b/b.txt\\n@@ -7,4 +7,4 @@ b6\\n b7\\n b8\\n b9\\n-b10\\n+b10 ours\\n","theirs.diff":"diff --git a/a.txt b/a.txt\\nindex 4f11e05..ef0fb82 100644\\n--- a/a.txt\\n+++ b/a.txt\\n@@ -7,4 +7,4 @@ a6\\n a7\\n a8\\n a9\\n-a10\\n+a10 theirs\\ndiff --git a/b.txt b/b.txt\\nindex 1ef9bdc..dc98110 100644\\n--- a/b.txt\\n+++ b/b.txt\\n@@ -1,4 +1,4 @@\\n-b1\\n+b1 theirs\\n b2\\n b3\\n b4\\n"},"id":"base-changed-both-fail"},{"argv":["base","ours.diff","theirs.diff"],"class":"base_changed","expect":{"diff":"ours.diff","exit":3,"path":"b.txt"},"files":{"base/a.txt":"a1\\na2\\na3\\n","base/b.txt":"b1\\nb2 changed\\nb3\\n","base/c.txt":"c1\\nc2 changed\\nc3\\n","ours.diff":"diff --git a/a.txt b/a.txt\\nindex 2cdcdb0..cf3a96c 100644\\n--- a/a.txt\\n+++ b/a.txt\\n@@ -1,3 +1,3 @@\\n a1\\n-a2\\n+a2 ours\\n a3\\ndiff --git a/b.txt b/b.txt\\nindex 5b27bfa..ca2324e 100644\\n--- a/b.txt\\n+++ b/b.txt\\n@@ -1,3 +1,3 @@\\n b1\\n-b2\\n+b2 ours\\n b3\\ndiff --git a/c.txt b/c.txt\\nindex fd585bc..d687b56 100644\\n--- a/c.txt\\n+++ b/c.txt\\n@@ -1,3 +1,3 @@\\n c1\\n-c2\\n+c2 ours\\n c3\\n","theirs.diff":"diff --git a/a.txt b/a.txt\\nindex 2cdcdb0..1341d7f 100644\\n--- a/a.txt\\n+++ b/a.txt\\n@@ -1,3 +1,3 @@\\n a1\\n a2\\n-a3\\n+a3 theirs\\n"},"id":"base-changed-first-failing-path"},{"argv":["base","ours.diff","theirs.diff"],"class":"base_changed","expect":{"diff":"ours.diff","exit":3,"path":"gone.txt"},"files":{"base/a.txt":"1\\n2\\n","ours.diff":"diff --git a/gone.txt b/gone.txt\\ndeleted file mode 100644\\nindex 01058d8..0000000\\n--- a/gone.txt\\n+++ /dev/null\\n@@ -1 +0,0 @@\\n-g\\n","theirs.diff":"diff --git a/a.txt b/a.txt\\nindex 1191247..0b66db0 100644\\n--- a/a.txt\\n+++ b/a.txt\\n@@ -1,2 +1,2 @@\\n 1\\n-2\\n+two\\n"},"id":"base-changed-removes-absent-path"},{"argv":["base","ours.diff","theirs.diff"],"class":"clean","expect":{"compared":["moved/notes.txt"],"conflicts":[],"exit":0},"files":{"base/moved/notes.txt":"line 1\\nline 2\\nline 3\\nline 4\\nline 5\\nline 6\\nline 7\\nline 8\\nline 9\\nline 10\\nline 11\\n","ours.diff":"diff --git a/moved/notes.txt b/moved/notes.txt\\nindex 9347bee..9e87b75 100644\\n--- a/moved/notes.txt\\n+++ b/moved/notes.txt\\n@@ -1,5 +1,5 @@\\n line 1\\n-line 2\\n+line 2 ours\\n line 3\\n line 4\\n line 5\\n","theirs.diff":"diff --git a/moved/notes.txt b/moved/notes.txt\\nindex 9347bee..605cc0e 100644\\n--- a/moved/notes.txt\\n+++ b/moved/notes.txt\\n@@ -7,5 +7,5 @@ line 6\\n line 7\\n line 8\\n line 9\\n-line 10\\n+line 10 theirs\\n line 11\\n"},"id":"clean-disjoint-edits~moved"},{"argv":["base","ours.diff","theirs.diff"],"class":"clean","expect":{"compared":["moved/config.txt"],"conflicts":[],"exit":0},"files":{"base/moved/config.txt":"host=localhost\\nport=8080\\ndebug=false\\n","ours.diff":"diff --git a/moved/config.txt b/moved/config.txt\\nindex 37bcf69..9a0a22a 100644\\n--- a/moved/config.txt\\n+++ b/moved/config.txt\\n@@ -1,3 +1,3 @@\\n host=localhost\\n-port=8080\\n+port=9090\\n debug=false\\n","theirs.diff":"diff --git a/moved/config.txt b/moved/config.txt\\nindex 37bcf69..9a0a22a 100644\\n--- a/moved/config.txt\\n+++ b/moved/config.txt\\n@@ -1,3 +1,3 @@\\n host=localhost\\n-port=8080\\n+port=9090\\n debug=false\\n"},"id":"clean-identical-edits~moved"},{"argv":["base","ours.diff","theirs.diff"],"class":"clean","expect":{"compared":[],"conflicts":[],"exit":0},"files":{"base/moved/a.txt":"alpha 1\\nalpha 2\\nalpha 3\\n","base/moved/b.txt":"beta 1\\nbeta 2\\nbeta 3\\n","ours.diff":"diff --git a/moved/a.txt b/moved/a.txt\\nindex 5abf022..2c8687d 100644\\n--- a/moved/a.txt\\n+++ b/moved/a.txt\\n@@ -1,3 +1,3 @@\\n alpha 1\\n-alpha 2\\n+alpha 2 ours\\n alpha 3\\n","theirs.diff":"diff --git a/moved/b.txt b/moved/b.txt\\nindex 13ceb90..05d0856 100644\\n--- a/moved/b.txt\\n+++ b/moved/b.txt\\n@@ -1,3 +1,3 @@\\n beta 1\\n-beta 2\\n+beta 2 theirs\\n beta 3\\n"},"id":"clean-no-shared-paths~moved"},{"argv":["base","ours.diff","theirs"],"class":"clean","expect":{"compared":[],"conflicts":[],"exit":0},"files":{"base/moved/existing.txt":"keep 1\\nkeep 2\\n","ours.diff":"diff --git a/moved/added.txt b/moved/added.txt\\nnew file mode 100644\\nindex 0000000..a3a1f63\\n--- /dev/null\\n+++ b/moved/added.txt\\n@@ -0,0 +1,2 @@\\n+new line 1\\n+new line 2\\n","theirs/moved/existing.txt":"keep 1\\nkeep 2\\n"},"id":"clean-one-side-adds-file~moved"},{"argv":["base","ours.diff","theirs"],"class":"clean","expect":{"compared":["moved/src/app.txt"],"conflicts":[],"exit":0},"files":{"base/moved/docs/info.txt":"doc 1\\ndoc 2\\n","base/moved/src/app.txt":"s1\\ns2\\ns3\\ns4\\ns5\\ns6\\ns7\\ns8\\ns9\\ns10\\ns11\\n","ours.diff":"diff --git a/moved/src/app.txt b/moved/src/app.txt\\nindex 5126791..f8816ed 100644\\n--- a/moved/src/app.txt\\n+++ b/moved/src/app.txt\\n@@ -1,5 +1,5 @@\\n s1\\n-s2\\n+s2 ours\\n s3\\n s4\\n s5\\n","theirs/moved/docs/info.txt":"doc 1\\ndoc 2 theirs\\n","theirs/moved/src/app.txt":"s1\\ns2\\ns3\\ns4\\ns5\\ns6\\ns7\\ns8\\ns9\\ns10 theirs\\ns11\\n"},"id":"clean-folder-disjoint-edits~moved"},{"argv":["base","ours.diff","theirs.diff"],"class":"clean","expect":{"compared":["moved/a.txt","moved/sub/b.txt"],"conflicts":[],"exit":0},"files":{"base/moved/a.txt":"a01\\na02\\na03\\na04\\na05\\na06\\na07\\na08\\na09\\na10\\na11\\na12\\na13\\na14\\na15\\na16\\n","base/moved/c.txt":"c01\\nc02\\nc03\\n","base/moved/sub/b.txt":"b01\\nb02\\nb03\\nb04\\nb05\\nb06\\nb07\\nb08\\nb09\\nb10\\n","ours.diff":"diff --git a/moved/a.txt b/moved/a.txt\\nindex 3a655e0..8e49fe3 100644\\n--- a/moved/a.txt\\n+++ b/moved/a.txt\\n@@ -1,5 +1,5 @@\\n a01\\n-a02\\n+a02 ours\\n a03\\n a04\\n a05\\n@@ -7,7 +7,7 @@ a06\\n a07\\n a08\\n a09\\n-a10\\n+a10 ours\\n a11\\n a12\\n a13\\ndiff --git a/moved/c.txt b/moved/c.txt\\nindex 2c6e8de..11717d2 100644\\n--- a/moved/c.txt\\n+++ b/moved/c.txt\\n@@ -1,3 +1,3 @@\\n c01\\n-c02\\n+c02 ours\\n c03\\ndiff --git a/moved/sub/b.txt b/moved/sub/b.txt\\nindex b2abe5a..1dfaf77 100644\\n--- a/moved/sub/b.txt\\n+++ b/moved/sub/b.txt\\n@@ -1,5 +1,5 @@\\n b01\\n-b02\\n+b02 ours\\n b03\\n b04\\n b05\\n","theirs.diff":"diff --git a/moved/a.txt b/moved/a.txt\\nindex 3a655e0..d41ef6b 100644\\n--- a/moved/a.txt\\n+++ b/moved/a.txt\\n@@ -3,7 +3,7 @@ a02\\n a03\\n a04\\n a05\\n-a06\\n+a06 theirs\\n a07\\n a08\\n a09\\n@@ -12,5 +12,5 @@ a11\\n a12\\n a13\\n a14\\n-a15\\n+a15 theirs\\n a16\\ndiff --git a/moved/sub/b.txt b/moved/sub/b.txt\\nindex b2abe5a..1ebf4bc 100644\\n--- a/moved/sub/b.txt\\n+++ b/moved/sub/b.txt\\n@@ -6,5 +6,5 @@ b05\\n b06\\n b07\\n b08\\n-b09\\n+b09 theirs\\n b10\\n"},"id":"clean-multi-file-multi-hunk~moved"},{"argv":["base","ours.diff","theirs.diff"],"class":"clean","expect":{"compared":[],"conflicts":[],"exit":0},"files":{"base/moved/todo.txt":"line 1\\nline 2\\nline 3\\nline 4\\nline 5\\nline 6\\nline 7\\nline 8\\n","ours.diff":"diff --git a/moved/todo.txt b/moved/todo.txt\\nindex c8b13a5..47e45f7 100644\\n--- a/moved/todo.txt\\n+++ b/moved/todo.txt\\n@@ -1,6 +1,6 @@\\n line 1\\n line 2\\n-line 3\\n+line 3 ours\\n line 4\\n line 5\\n line 6\\n","theirs.diff":""},"id":"clean-theirs-empty-diff~moved"},{"argv":["base","ours.diff","theirs.diff"],"class":"clean","expect":{"compared":["moved/old.txt"],"conflicts":[],"exit":0},"files":{"base/moved/keep.txt":"line 1\\nline 2\\nline 3\\nline 4\\nline 5\\nline 6\\nline 7\\nline 8\\n","base/moved/old.txt":"retired\\n","ours.diff":"diff --git a/moved/keep.txt b/moved/keep.txt\\nindex c8b13a5..91fb62f 100644\\n--- a/moved/keep.txt\\n+++ b/moved/keep.txt\\n@@ -1,4 +1,4 @@\\n-line 1\\n+line 1 ours\\n line 2\\n line 3\\n line 4\\ndiff --git a/moved/old.txt b/moved/old.txt\\ndeleted file mode 100644\\nindex b4d9a14..0000000\\n--- a/moved/old.txt\\n+++ /dev/null\\n@@ -1 +0,0 @@\\n-retired\\n","theirs.diff":"diff --git a/moved/old.txt b/moved/old.txt\\ndeleted file mode 100644\\nindex b4d9a14..0000000\\n--- a/moved/old.txt\\n+++ /dev/null\\n@@ -1 +0,0 @@\\n-retired\\n"},"id":"clean-both-remove-same-path~moved"},{"argv":["base","ours.diff","theirs"],"class":"clean","expect":{"compared":["moved/old.txt"],"conflicts":[],"exit":0},"files":{"base/moved/keep.txt":"line 1\\nline 2\\nline 3\\nline 4\\nline 5\\nline 6\\nline 7\\nline 8\\n","base/moved/old.txt":"retired\\n","ours.diff":"diff --git a/moved/old.txt b/moved/old.txt\\ndeleted file mode 100644\\nindex b4d9a14..0000000\\n--- a/moved/old.txt\\n+++ /dev/null\\n@@ -1 +0,0 @@\\n-retired\\n","theirs/moved/keep.txt":"line 1\\nline 2\\nline 3\\nline 4\\nline 5\\nline 6\\nline 7\\nline 8 theirs\\n"},"id":"clean-folder-both-remove-same-path~moved"},{"argv":["base","ours.diff","theirs.diff"],"class":"clean","expect":{"compared":["moved/notes.txt"],"conflicts":[],"exit":0},"files":{"base/moved/blob.dat":"head\\u0000body\\n","base/moved/notes.txt":"line 1\\nline 2\\nline 3\\nline 4\\nline 5\\nline 6\\nline 7\\nline 8\\n","ours.diff":"diff --git a/moved/blob.dat b/moved/blob.dat\\nindex 7fa745e57d04ef0b84f6c65d8fb37324696d006a..35d8a038d762ee4df73bf1d9e8a0e6545a9e6cb1 100644\\nGIT binary patch\\nliteral 10\\nRcmc~uO-y0PFD)wO0ss@R17-jK\\n\\nliteral 10\\nRcmc~uO-x}(%1^1}0ss>^14{q^\\n\\ndiff --git a/moved/notes.txt b/moved/notes.txt\\nindex c8b13a5..6684f1e 100644\\n--- a/moved/notes.txt\\n+++ b/moved/notes.txt\\n@@ -1,5 +1,5 @@\\n line 1\\n-line 2\\n+line 2 ours\\n line 3\\n line 4\\n line 5\\n","theirs.diff":"diff --git a/moved/blob.dat b/moved/blob.dat\\nindex 7fa745e57d04ef0b84f6c65d8fb37324696d006a..4a971197bc4e9ae6885b292a320cb7f92ea60e90 100644\\nGIT binary patch\\nliteral 12\\nTcmc~uO-x}Z$w<vCD&_(J91sL7\\n\\nliteral 10\\nRcmc~uO-x}(%1^1}0ss>^14{q^\\n\\ndiff --git a/moved/notes.txt b/moved/notes.txt\\nindex c8b13a5..1e8ecc0 100644\\n--- a/moved/notes.txt\\n+++ b/moved/notes.txt\\n@@ -4,5 +4,5 @@ line 3\\n line 4\\n line 5\\n line 6\\n-line 7\\n+line 7 theirs\\n line 8\\n"},"id":"clean-nul-byte-not-compared~moved"},{"argv":["base","ours.diff","theirs"],"class":"clean","expect":{"compared":[],"conflicts":[],"exit":0},"files":{"base/moved/data.txt":"alpha\\nbeta\\n","ours.diff":"diff --git a/moved/data.txt b/moved/data.txt\\nindex fbbee86..33c71c1 100644\\n--- a/moved/data.txt\\n+++ b/moved/data.txt\\n@@ -1,2 +1,2 @@\\n alpha\\n-beta\\n+beta ours\\n","theirs/moved/data.txt":"alpha\\nbeta\\u0000theirs\\n"},"id":"clean-nul-byte-in-folder~moved"},{"argv":["base","ours.diff","theirs.diff"],"class":"clean","expect":{"compared":["moved/my notes.txt"],"conflicts":[],"exit":0},"files":{"base/moved/my notes.txt":"line 1\\nline 2\\nline 3\\nline 4\\nline 5\\nline 6\\nline 7\\nline 8\\n","ours.diff":"diff --git a/moved/my notes.txt b/moved/my notes.txt\\nindex c8b13a5..91fb62f 100644\\n--- a/moved/my notes.txt\\t\\n+++ b/moved/my notes.txt\\t\\n@@ -1,4 +1,4 @@\\n-line 1\\n+line 1 ours\\n line 2\\n line 3\\n line 4\\n","theirs.diff":"diff --git a/moved/my notes.txt b/moved/my notes.txt\\nindex c8b13a5..c6e42e7 100644\\n--- a/moved/my notes.txt\\t\\n+++ b/moved/my notes.txt\\t\\n@@ -5,4 +5,4 @@ line 4\\n line 5\\n line 6\\n line 7\\n-line 8\\n+line 8 theirs\\n"},"id":"clean-path-with-blank~moved"},{"argv":["base","ours.diff","theirs.diff"],"class":"conflict","expect":{"compared":["moved/config.txt"],"conflicts":[{"path":"moved/config.txt","regions":[[2,2]]}],"exit":0},"files":{"base/moved/config.txt":"host=localhost\\nport=8080\\ntimeout=30\\nretries=3\\n","ours.diff":"diff --git a/moved/config.txt b/moved/config.txt\\nindex 979e5ce..10d5cdc 100644\\n--- a/moved/config.txt\\n+++ b/moved/config.txt\\n@@ -1,4 +1,4 @@\\n host=localhost\\n-port=8080\\n+port=9000\\n timeout=30\\n retries=3\\n","theirs.diff":"diff --git a/moved/config.txt b/moved/config.txt\\nindex 979e5ce..c1f629e 100644\\n--- a/moved/config.txt\\n+++ b/moved/config.txt\\n@@ -1,4 +1,4 @@\\n host=localhost\\n-port=8080\\n+port=7000\\n timeout=30\\n retries=3\\n"},"id":"conflict-same-line~moved"},{"argv":["base","ours.diff","theirs.diff"],"class":"conflict","expect":{"compared":["moved/items.txt"],"conflicts":[{"path":"moved/items.txt","regions":[[5,5]]}],"exit":0},"files":{"base/moved/items.txt":"items:\\n- apple\\n- banana\\n- cherry\\n","ours.diff":"diff --git a/moved/items.txt b/moved/items.txt\\nindex 91d9446..ac24662 100644\\n--- a/moved/items.txt\\n+++ b/moved/items.txt\\n@@ -2,3 +2,4 @@ items:\\n - apple\\n - banana\\n - cherry\\n+- date\\n","theirs.diff":"diff --git a/moved/items.txt b/moved/items.txt\\nindex 91d9446..ed7aeb5 100644\\n--- a/moved/items.txt\\n+++ b/moved/items.txt\\n@@ -2,3 +2,4 @@ items:\\n - apple\\n - banana\\n - cherry\\n+- elderberry\\n"},"id":"conflict-append-end~moved"},{"argv":["base","ours.diff","theirs.diff"],"class":"conflict","expect":{"compared":["moved/note.txt"],"conflicts":[{"path":"moved/note.txt","regions":[[1,5]]}],"exit":0},"files":{"base/moved/note.txt":"line 1\\nline 2\\nline 3\\nline 4\\n","ours.diff":"diff --git a/moved/note.txt b/moved/note.txt\\nindex 9c2a709..76b92ff 100644\\n--- a/moved/note.txt\\n+++ b/moved/note.txt\\n@@ -1,4 +1,5 @@\\n line 1\\n-line 2\\n+line 2 edited\\n line 3\\n line 4\\n+line 5 added\\n","theirs.diff":"diff --git a/moved/note.txt b/moved/note.txt\\ndeleted file mode 100644\\nindex 9c2a709..0000000\\n--- a/moved/note.txt\\n+++ /dev/null\\n@@ -1,4 +0,0 @@\\n-line 1\\n-line 2\\n-line 3\\n-line 4\\n"},"id":"conflict-theirs-deletes-ours-edits~moved"},{"argv":["base","ours.diff","theirs.diff"],"class":"conflict","expect":{"compared":["moved/note.txt"],"conflicts":[{"path":"moved/note.txt","regions":[[1,0]]}],"exit":0},"files":{"base/moved/note.txt":"line 1\\nline 2\\nline 3\\nline 4\\n","ours.diff":"diff --git a/moved/note.txt b/moved/note.txt\\ndeleted file mode 100644\\nindex 9c2a709..0000000\\n--- a/moved/note.txt\\n+++ /dev/null\\n@@ -1,4 +0,0 @@\\n-line 1\\n-line 2\\n-line 3\\n-line 4\\n","theirs.diff":"diff --git a/moved/note.txt b/moved/note.txt\\nindex 9c2a709..542e03c 100644\\n--- a/moved/note.txt\\n+++ b/moved/note.txt\\n@@ -1,4 +1,4 @@\\n line 1\\n-line 2\\n+line 2 edited\\n line 3\\n line 4\\n"},"id":"conflict-ours-deletes-theirs-edits~moved"},{"argv":["base","ours.diff","theirs.diff"],"class":"conflict","expect":{"compared":["moved/steps.txt"],"conflicts":[{"path":"moved/steps.txt","regions":[[4,3]]}],"exit":0},"files":{"base/moved/steps.txt":"step 1\\nstep 2\\nstep 3\\nremove me\\nstep 5\\nstep 6\\nstep 7\\n","ours.diff":"diff --git a/moved/steps.txt b/moved/steps.txt\\nindex 39106ef..e5847c8 100644\\n--- a/moved/steps.txt\\n+++ b/moved/steps.txt\\n@@ -1,7 +1,6 @@\\n step 1\\n step 2\\n step 3\\n-remove me\\n step 5\\n step 6\\n step 7\\n","theirs.diff":"diff --git a/moved/steps.txt b/moved/steps.txt\\nindex 39106ef..c06a30f 100644\\n--- a/moved/steps.txt\\n+++ b/moved/steps.txt\\n@@ -1,7 +1,7 @@\\n step 1\\n step 2\\n step 3\\n-remove me\\n+keep me updated\\n step 5\\n step 6\\n step 7\\n"},"id":"conflict-empty-ours-side~moved"},{"argv":["base","ours.diff","theirs.diff"],"class":"conflict","expect":{"compared":["moved/doc.txt"],"conflicts":[{"path":"moved/doc.txt","regions":[[2,4],[13,13]]}],"exit":0},"files":{"base/moved/doc.txt":"h1\\nalpha\\nm1\\nm2\\nm3\\nm4\\nm5\\nm6\\nm7\\nm8\\nomega\\ntail\\n","ours.diff":"diff --git a/moved/doc.txt b/moved/doc.txt\\nindex 9cc434b..12680e5 100644\\n--- a/moved/doc.txt\\n+++ b/moved/doc.txt\\n@@ -1,5 +1,7 @@\\n h1\\n-alpha\\n+alpha_o1\\n+alpha_o2\\n+alpha_o3\\n m1\\n m2\\n m3\\n@@ -8,5 +10,5 @@ m5\\n m6\\n m7\\n m8\\n-omega\\n+omega_ours\\n tail\\n","theirs.diff":"diff --git a/moved/doc.txt b/moved/doc.txt\\nindex 9cc434b..e007702 100644\\n--- a/moved/doc.txt\\n+++ b/moved/doc.txt\\n@@ -1,5 +1,5 @@\\n h1\\n-alpha\\n+alpha_theirs\\n m1\\n m2\\n m3\\n@@ -8,5 +8,5 @@ m5\\n m6\\n m7\\n m8\\n-omega\\n+omega_theirs\\n tail\\n"},"id":"conflict-two-regions-same-file~moved"},{"argv":["base","ours.diff","theirs.diff"],"class":"conflict","expect":{"compared":["moved/alpha.txt","moved/gamma.txt","moved/lib/beta.txt"],"conflicts":[{"path":"moved/lib/beta.txt","regions":[[3,3]]}],"exit":0},"files":{"base/moved/alpha.txt":"a1\\na2\\na3\\na4\\na5\\na6\\na7\\na8\\na9\\n","base/moved/gamma.txt":"g1\\ng2\\ng3\\ng4\\ng5\\ng6\\ng7\\ng8\\ng9\\n","base/moved/lib/beta.txt":"b1\\nb2\\nb3\\nb4\\nb5\\n","base/moved/only_ours.txt":"o1\\no2\\no3\\n","ours.diff":"diff --git a/moved/alpha.txt b/moved/alpha.txt\\nindex 71df6fd..f46709c 100644\\n--- a/moved/alpha.txt\\n+++ b/moved/alpha.txt\\n@@ -1,5 +1,5 @@\\n a1\\n-a2\\n+a2 ours\\n a3\\n a4\\n a5\\ndiff --git a/moved/gamma.txt b/moved/gamma.txt\\nindex dbcc968..2441786 100644\\n--- a/moved/gamma.txt\\n+++ b/moved/gamma.txt\\n@@ -1,5 +1,5 @@\\n g1\\n-g2\\n+g2 ours\\n g3\\n g4\\n g5\\ndiff --git a/moved/lib/beta.txt b/moved/lib/beta.txt\\nindex 7e43a98..8341276 100644\\n--- a/moved/lib/beta.txt\\n+++ b/moved/lib/beta.txt\\n@@ -1,5 +1,5 @@\\n b1\\n b2\\n-b3\\n+b3 ours\\n b4\\n b5\\ndiff --git a/moved/only_ours.txt b/moved/only_ours.txt\\nindex e03842b..7d53d6a 100644\\n--- a/moved/only_ours.txt\\n+++ b/moved/only_ours.txt\\n@@ -1,3 +1,3 @@\\n o1\\n-o2\\n+o2 ours\\n o3\\n","theirs.diff":"diff --git a/moved/alpha.txt b/moved/alpha.txt\\nindex 71df6fd..418f884 100644\\n--- a/moved/alpha.txt\\n+++ b/moved/alpha.txt\\n@@ -5,5 +5,5 @@ a4\\n a5\\n a6\\n a7\\n-a8\\n+a8 theirs\\n a9\\ndiff --git a/moved/gamma.txt b/moved/gamma.txt\\nindex dbcc968..939b4da 100644\\n--- a/moved/gamma.txt\\n+++ b/moved/gamma.txt\\n@@ -5,5 +5,5 @@ g4\\n g5\\n g6\\n g7\\n-g8\\n+g8 theirs\\n g9\\ndiff --git a/moved/lib/beta.txt b/moved/lib/beta.txt\\nindex 7e43a98..ff74045 100644\\n--- a/moved/lib/beta.txt\\n+++ b/moved/lib/beta.txt\\n@@ -1,5 +1,5 @@\\n b1\\n b2\\n-b3\\n+b3 theirs\\n b4\\n b5\\n"},"id":"conflict-one-of-many-files~moved"},{"argv":["base","ours.diff","theirs"],"class":"conflict","expect":{"compared":["moved/app.txt"],"conflicts":[{"path":"moved/app.txt","regions":[[3,3]]}],"exit":0},"files":{"base/moved/app.txt":"k1=1\\nk2=2\\nk3=3\\nk4=4\\nk5=5\\n","base/moved/extra.txt":"x=1\\ny=2\\n","ours.diff":"diff --git a/moved/app.txt b/moved/app.txt\\nindex dc8be25..618772c 100644\\n--- a/moved/app.txt\\n+++ b/moved/app.txt\\n@@ -1,5 +1,5 @@\\n k1=1\\n k2=2\\n-k3=3\\n+k3=ours\\n k4=4\\n k5=5\\n","theirs/moved/app.txt":"k1=1\\nk2=2\\nk3=theirs\\nk4=4\\nk5=5\\n","theirs/moved/extra.txt":"x=99\\ny=2\\n"},"id":"conflict-folder-same-line~moved"},{"argv":["base","ours.diff","theirs.diff"],"class":"conflict","expect":{"compared":["moved/added.txt"],"conflicts":[{"path":"moved/added.txt","regions":[[1,3]]}],"exit":0},"files":{"base/moved/readme.txt":"base file\\n","ours.diff":"diff --git a/moved/added.txt b/moved/added.txt\\nnew file mode 100644\\nindex 0000000..74e6aa1\\n--- /dev/null\\n+++ b/moved/added.txt\\n@@ -0,0 +1,3 @@\\n+ours line 1\\n+ours line 2\\n+ours line 3\\n","theirs.diff":"diff --git a/moved/added.txt b/moved/added.txt\\nnew file mode 100644\\nindex 0000000..3b05dd0\\n--- /dev/null\\n+++ b/moved/added.txt\\n@@ -0,0 +1,2 @@\\n+theirs line 1\\n+theirs line 2\\n"},"id":"conflict-both-add-same-path~moved"},{"argv":["base","ours.diff","theirs.diff"],"class":"conflict","expect":{"compared":["moved/end.txt"],"conflicts":[{"path":"moved/end.txt","regions":[[3,3]]}],"exit":0},"files":{"base/moved/end.txt":"one\\ntwo\\nthree","ours.diff":"diff --git a/moved/end.txt b/moved/end.txt\\nindex 54d55bf..5efbf6f 100644\\n--- a/moved/end.txt\\n+++ b/moved/end.txt\\n@@ -1,3 +1,3 @@\\n one\\n two\\n-three\\n\\\\ No newline at end of file\\n+three ours\\n\\\\ No newline at end of file\\n","theirs.diff":"diff --git a/moved/end.txt b/moved/end.txt\\nindex 54d55bf..6ad04e7 100644\\n--- a/moved/end.txt\\n+++ b/moved/end.txt\\n@@ -1,3 +1,3 @@\\n one\\n two\\n-three\\n\\\\ No newline at end of file\\n+three theirs\\n\\\\ No newline at end of file\\n"},"id":"conflict-no-final-newline~moved"},{"argv":["base","ours.diff","theirs.diff"],"class":"conflict","expect":{"compared":["moved/win.txt"],"conflicts":[{"path":"moved/win.txt","regions":[[2,2]]}],"exit":0},"files":{"base/moved/win.txt":"one\\r\\ntwo\\r\\nthree\\r\\nfour\\r\\n","ours.diff":"diff --git a/moved/win.txt b/moved/win.txt\\nindex 7fbf4d8..958adf2 100644\\n--- a/moved/win.txt\\n+++ b/moved/win.txt\\n@@ -1,4 +1,4 @@\\n one\\r\\n-two\\r\\n+two ours\\r\\n three\\r\\n four\\r\\n","theirs.diff":"diff --git a/moved/win.txt b/moved/win.txt\\nindex 7fbf4d8..06928b7 100644\\n--- a/moved/win.txt\\n+++ b/moved/win.txt\\n@@ -1,4 +1,4 @@\\n one\\r\\n-two\\r\\n+two theirs\\r\\n three\\r\\n four\\r\\n"},"id":"conflict-crlf~moved"},{"argv":["base","ours.diff","theirs"],"class":"conflict","expect":{"compared":["moved/docs/read me.txt"],"conflicts":[{"path":"moved/docs/read me.txt","regions":[[4,4]]}],"exit":0},"files":{"base/moved/docs/read me.txt":"line 1\\nline 2\\nline 3\\nline 4\\nline 5\\nline 6\\nline 7\\nline 8\\n","ours.diff":"diff --git a/moved/docs/read me.txt b/moved/docs/read me.txt\\nindex c8b13a5..d767c3b 100644\\n--- a/moved/docs/read me.txt\\t\\n+++ b/moved/docs/read me.txt\\t\\n@@ -1,7 +1,7 @@\\n line 1\\n line 2\\n line 3\\n-line 4\\n+line 4 ours\\n line 5\\n line 6\\n line 7\\n","theirs/moved/docs/read me.txt":"line 1\\nline 2\\nline 3\\nline 4 theirs\\nline 5\\nline 6\\nline 7\\nline 8\\n"},"id":"conflict-path-with-blank~moved"},{"argv":["base","ours.diff","theirs"],"class":"conflict","expect":{"compared":["moved/plan.txt"],"conflicts":[{"path":"moved/plan.txt","regions":[[1,4]]}],"exit":0},"files":{"base/moved/k.txt":"k\\n","base/moved/plan.txt":"a\\nb\\nc\\nd\\n","ours.diff":"diff --git a/moved/plan.txt b/moved/plan.txt\\nindex d68dd40..289ab12 100644\\n--- a/moved/plan.txt\\n+++ b/moved/plan.txt\\n@@ -1,4 +1,4 @@\\n a\\n-b\\n+b ours\\n c\\n d\\n","theirs/moved/k.txt":"k\\n"},"id":"conflict-folder-theirs-removes-ours-edits~moved"},{"argv":["base","ours.diff","theirs"],"class":"conflict","expect":{"compared":["moved/plan.txt"],"conflicts":[{"path":"moved/plan.txt","regions":[[1,0]]}],"exit":0},"files":{"base/moved/k.txt":"k\\n","base/moved/plan.txt":"a\\nb\\nc\\nd\\n","ours.diff":"diff --git a/moved/plan.txt b/moved/plan.txt\\ndeleted file mode 100644\\nindex d68dd40..0000000\\n--- a/moved/plan.txt\\n+++ /dev/null\\n@@ -1,4 +0,0 @@\\n-a\\n-b\\n-c\\n-d\\n","theirs/moved/k.txt":"k\\n","theirs/moved/plan.txt":"a\\nb\\nc theirs\\nd\\n"},"id":"conflict-folder-ours-removes-theirs-edits~moved"},{"argv":["base","ours.diff","theirs.diff"],"class":"missing","expect":{"exit":2,"what":"base"},"files":{"ours.diff":"diff --git a/moved/a.txt b/moved/a.txt\\nindex a92d664..8a37cde 100644\\n--- a/moved/a.txt\\n+++ b/moved/a.txt\\n@@ -1,3 +1,3 @@\\n-line 1\\n+line 1 ours\\n line 2\\n line 3\\n","theirs.diff":"diff --git a/moved/a.txt b/moved/a.txt\\nindex a92d664..26310e5 100644\\n--- a/moved/a.txt\\n+++ b/moved/a.txt\\n@@ -1,3 +1,3 @@\\n line 1\\n line 2\\n-line 3\\n+line 3 theirs\\n"},"id":"missing-base~moved"},{"argv":["base","ours.diff","theirs.diff"],"class":"missing","expect":{"exit":2,"what":"ours.diff"},"files":{"base/moved/a.txt":"line 1\\nline 2\\nline 3\\n","theirs.diff":"diff --git a/moved/a.txt b/moved/a.txt\\nindex a92d664..26310e5 100644\\n--- a/moved/a.txt\\n+++ b/moved/a.txt\\n@@ -1,3 +1,3 @@\\n line 1\\n line 2\\n-line 3\\n+line 3 theirs\\n"},"id":"missing-ours~moved"},{"argv":["base","ours.diff","theirs.diff"],"class":"missing","expect":{"exit":2,"what":"theirs.diff"},"files":{"base/moved/a.txt":"line 1\\nline 2\\nline 3\\n","ours.diff":"diff --git a/moved/a.txt b/moved/a.txt\\nindex a92d664..8a37cde 100644\\n--- a/moved/a.txt\\n+++ b/moved/a.txt\\n@@ -1,3 +1,3 @@\\n-line 1\\n+line 1 ours\\n line 2\\n line 3\\n"},"id":"missing-theirs~moved"},{"argv":["base","ours.diff","theirs.diff"],"class":"missing","expect":{"exit":2,"what":"base"},"files":{"theirs.diff":"diff --git a/moved/a.txt b/moved/a.txt\\nindex a92d664..26310e5 100644\\n--- a/moved/a.txt\\n+++ b/moved/a.txt\\n@@ -1,3 +1,3 @@\\n line 1\\n line 2\\n-line 3\\n+line 3 theirs\\n"},"id":"missing-base-and-ours~moved"},{"argv":["base","ours.diff","theirs"],"class":"missing","expect":{"exit":2,"what":"ours.diff"},"files":{"base/moved/a.txt":"line 1\\nline 2\\nline 3\\n"},"id":"missing-ours-and-theirs~moved"},{"argv":["base","ours.diff","theirs.diff"],"class":"missing","expect":{"exit":2,"what":"base"},"files":{"base":"a file where the folder is due\\n","ours.diff":"diff --git a/moved/a.txt b/moved/a.txt\\nindex d00491f..0cfbf08 100644\\n--- a/moved/a.txt\\n+++ b/moved/a.txt\\n@@ -1 +1 @@\\n-1\\n+2\\n","theirs.diff":"diff --git a/moved/a.txt b/moved/a.txt\\nindex d00491f..00750ed 100644\\n--- a/moved/a.txt\\n+++ b/moved/a.txt\\n@@ -1 +1 @@\\n-1\\n+3\\n"},"id":"missing-base-is-a-file~moved"},{"argv":["base","ours.diff","theirs"],"class":"missing","expect":{"exit":2,"what":"ours.diff"},"files":{"base/moved/a.txt":"1\\n","ours.diff/":null,"theirs/moved/a.txt":"3\\n"},"id":"missing-ours-is-a-folder~moved"},{"argv":["base","ours.diff","theirs.diff"],"class":"base_changed","expect":{"diff":"ours.diff","exit":3,"path":"moved/a.txt"},"files":{"base/moved/a.txt":"l1\\nl2 changed\\nl3\\nl4\\nl5\\nl6\\nl7\\nl8\\nl9\\nl10\\nl11\\nl12\\n","ours.diff":"diff --git a/moved/a.txt b/moved/a.txt\\nindex 1b2a1c5..1687fd9 100644\\n--- a/moved/a.txt\\n+++ b/moved/a.txt\\n@@ -1,5 +1,5 @@\\n l1\\n-l2\\n+l2 ours\\n l3\\n l4\\n l5\\n","theirs.diff":"diff --git a/moved/a.txt b/moved/a.txt\\nindex 1b2a1c5..7164320 100644\\n--- a/moved/a.txt\\n+++ b/moved/a.txt\\n@@ -8,5 +8,5 @@ l7\\n l8\\n l9\\n l10\\n-l11\\n+l11 theirs\\n l12\\n"},"id":"base-changed-hunk-mismatch~moved"},{"argv":["base","ours.diff","theirs.diff"],"class":"base_changed","expect":{"diff":"ours.diff","exit":3,"path":"moved/a.txt"},"files":{"base/moved/keep.txt":"stay\\n","ours.diff":"diff --git a/moved/a.txt b/moved/a.txt\\nindex 4cb29ea..e477f35 100644\\n--- a/moved/a.txt\\n+++ b/moved/a.txt\\n@@ -1,3 +1,3 @@\\n one\\n-two\\n+two ours\\n three\\n","theirs.diff":"diff --git a/moved/keep.txt b/moved/keep.txt\\nindex efbf15d..2557542 100644\\n--- a/moved/keep.txt\\n+++ b/moved/keep.txt\\n@@ -1 +1 @@\\n-stay\\n+stay theirs\\n"},"id":"base-changed-missing-target-file~moved"},{"argv":["base","ours.diff","theirs.diff"],"class":"base_changed","expect":{"diff":"ours.diff","exit":3,"path":"moved/new.txt"},"files":{"base/moved/keep.txt":"stay\\n","base/moved/new.txt":"already exists\\n","ours.diff":"diff --git a/moved/new.txt b/moved/new.txt\\nnew file mode 100644\\nindex 0000000..566c1d2\\n--- /dev/null\\n+++ b/moved/new.txt\\n@@ -0,0 +1 @@\\n+created by ours\\n","theirs.diff":"diff --git a/moved/keep.txt b/moved/keep.txt\\nindex efbf15d..2557542 100644\\n--- a/moved/keep.txt\\n+++ b/moved/keep.txt\\n@@ -1 +1 @@\\n-stay\\n+stay theirs\\n"},"id":"base-changed-create-existing-file~moved"},{"argv":["base","ours.diff","theirs.diff"],"class":"base_changed","expect":{"diff":"theirs.diff","exit":3,"path":"moved/a.txt"},"files":{"base/moved/a.txt":"l1\\nl2\\nl3\\nl4\\nl5\\nl6\\nl7\\nl8\\nl9\\nl10\\nl11 changed\\nl12\\n","ours.diff":"diff --git a/moved/a.txt b/moved/a.txt\\nindex 1b2a1c5..1687fd9 100644\\n--- a/moved/a.txt\\n+++ b/moved/a.txt\\n@@ -1,5 +1,5 @@\\n l1\\n-l2\\n+l2 ours\\n l3\\n l4\\n l5\\n","theirs.diff":"diff --git a/moved/a.txt b/moved/a.txt\\nindex 1b2a1c5..7164320 100644\\n--- a/moved/a.txt\\n+++ b/moved/a.txt\\n@@ -8,5 +8,5 @@ l7\\n l8\\n l9\\n l10\\n-l11\\n+l11 theirs\\n l12\\n"},"id":"base-changed-theirs-fails~moved"},{"argv":["base","ours.diff","theirs.diff"],"class":"base_changed","expect":{"diff":"ours.diff","exit":3,"path":"moved/b.txt"},"files":{"base/moved/a.txt":"a1\\na2\\na3\\na4\\na5\\na6\\na7\\na8\\na9\\na10 changed\\n","base/moved/b.txt":"b1\\nb2\\nb3\\nb4\\nb5\\nb6\\nb7\\nb8\\nb9\\nb10 changed\\n","ours.diff":"diff --git a/moved/a.txt b/moved/a.txt\\nindex 4f11e05..349aec0 100644\\n--- a/moved/a.txt\\n+++ b/moved/a.txt\\n@@ -1,4 +1,4 @@\\n-a1\\n+a1 ours\\n a2\\n a3\\n a4\\ndiff --git a/moved/b.txt b/moved/b.txt\\nindex 1ef9bdc..e8fcbb7 100644\\n--- a/moved/b.txt\\n+++ b/moved/b.txt\\n@@ -7,4 +7,4 @@ b6\\n b7\\n b8\\n b9\\n-b10\\n+b10 ours\\n","theirs.diff":"diff --git a/moved/a.txt b/moved/a.txt\\nindex 4f11e05..ef0fb82 100644\\n--- a/moved/a.txt\\n+++ b/moved/a.txt\\n@@ -7,4 +7,4 @@ a6\\n a7\\n a8\\n a9\\n-a10\\n+a10 theirs\\ndiff --git a/moved/b.txt b/moved/b.txt\\nindex 1ef9bdc..dc98110 100644\\n--- a/moved/b.txt\\n+++ b/moved/b.txt\\n@@ -1,4 +1,4 @@\\n-b1\\n+b1 theirs\\n b2\\n b3\\n b4\\n"},"id":"base-changed-both-fail~moved"},{"argv":["base","ours.diff","theirs.diff"],"class":"base_changed","expect":{"diff":"ours.diff","exit":3,"path":"moved/b.txt"},"files":{"base/moved/a.txt":"a1\\na2\\na3\\n","base/moved/b.txt":"b1\\nb2 changed\\nb3\\n","base/moved/c.txt":"c1\\nc2 changed\\nc3\\n","ours.diff":"diff --git a/moved/a.txt b/moved/a.txt\\nindex 2cdcdb0..cf3a96c 100644\\n--- a/moved/a.txt\\n+++ b/moved/a.txt\\n@@ -1,3 +1,3 @@\\n a1\\n-a2\\n+a2 ours\\n a3\\ndiff --git a/moved/b.txt b/moved/b.txt\\nindex 5b27bfa..ca2324e 100644\\n--- a/moved/b.txt\\n+++ b/moved/b.txt\\n@@ -1,3 +1,3 @@\\n b1\\n-b2\\n+b2 ours\\n b3\\ndiff --git a/moved/c.txt b/moved/c.txt\\nindex fd585bc..d687b56 100644\\n--- a/moved/c.txt\\n+++ b/moved/c.txt\\n@@ -1,3 +1,3 @@\\n c1\\n-c2\\n+c2 ours\\n c3\\n","theirs.diff":"diff --git a/moved/a.txt b/moved/a.txt\\nindex 2cdcdb0..1341d7f 100644\\n--- a/moved/a.txt\\n+++ b/moved/a.txt\\n@@ -1,3 +1,3 @@\\n a1\\n a2\\n-a3\\n+a3 theirs\\n"},"id":"base-changed-first-failing-path~moved"},{"argv":["base","ours.diff","theirs.diff"],"class":"base_changed","expect":{"diff":"ours.diff","exit":3,"path":"moved/gone.txt"},"files":{"base/moved/a.txt":"1\\n2\\n","ours.diff":"diff --git a/moved/gone.txt b/moved/gone.txt\\ndeleted file mode 100644\\nindex 01058d8..0000000\\n--- a/moved/gone.txt\\n+++ /dev/null\\n@@ -1 +0,0 @@\\n-g\\n","theirs.diff":"diff --git a/moved/a.txt b/moved/a.txt\\nindex 1191247..0b66db0 100644\\n--- a/moved/a.txt\\n+++ b/moved/a.txt\\n@@ -1,2 +1,2 @@\\n 1\\n-2\\n+two\\n"},"id":"base-changed-removes-absent-path~moved"}]')


# -- from whole files to a case a tool can be run on

def lay_out(case: dict) -> dict:
    """The case as files in a folder, the arguments, and what is expected of them. The diffs are
    made by `git diff --no-index` from the whole files, never written by hand."""
    base = dict(case.get("base") or {})
    sides = {name: over(base, case.get(name) or {}) for name in ("ours", "theirs")}
    drop = case.get("drop") or []
    drop = [drop] if isinstance(drop, str) else list(drop)
    other = case.get("wrong_kind") or []
    other = [other] if isinstance(other, str) else list(other)
    as_folder = case.get("theirs_as", "diff") == "folder"
    argv = {"base": "base", "ours": "ours.diff", "theirs": "theirs" if as_folder else "theirs.diff"}
    files = {}
    if "base" in other:
        files["base"] = "a file where the folder is due\n"
    elif "base" not in drop:
        folder(files, "base", case.get("shown_base", base) if case["class"] == "base_changed" else base)
    if "ours" in other:
        files["ours.diff/"] = None                   # a folder where the diff is due
    elif "ours" not in drop:
        files["ours.diff"] = diff(base, sides["ours"])
    if "theirs" not in drop:
        if as_folder:
            folder(files, "theirs", sides["theirs"])
        else:
            files["theirs.diff"] = diff(base, sides["theirs"])
    expect = dict(case["expect"])
    for key in ("what", "diff"):                     # named as the argument is given
        if key in expect:
            expect[key] = argv[expect[key]]
    return {"id": case["id"], "class": case["class"], "files": files,
            "argv": [argv["base"], argv["ours"], argv["theirs"]], "expect": expect}


def moved(case: dict) -> dict:
    """The same case with every path under one more folder. What is expected moves with it."""
    under = lambda path: f"{MOVED}/{path}"                                                   # noqa: E731
    out = {**case, "id": f"{case['id']}~{MOVED}"}
    for part in ("base", "ours", "theirs", "shown_base"):
        if isinstance(case.get(part), dict):
            out[part] = {under(path): text for path, text in case[part].items()}
    expect = dict(case["expect"])
    if "compared" in expect:
        expect["compared"] = [under(path) for path in expect["compared"]]
        expect["conflicts"] = [{**c, "path": under(c["path"])} for c in expect["conflicts"]]
    if isinstance(expect.get("path"), str):
        expect["path"] = under(expect["path"])
    return {**out, "expect": expect}


class ToolListLoader(yaml.SafeLoader):
    """Read literal mappings without silently accepting duplicate keys or aliases."""

    def get_single_data(self):
        root = self.get_single_node()
        if root is None or root.start_mark.column != 0:
            raise yaml.YAMLError("tool list must start at the margin")
        return self.construct_document(root)

    def compose_node(self, parent, index):
        if self.check_event(yaml.AliasEvent):
            raise yaml.YAMLError("alias in tool list")
        return super().compose_node(parent, index)

    def construct_mapping(self, node, deep=False):
        if not isinstance(node, yaml.MappingNode):
            raise yaml.YAMLError("expected a mapping in tool list")
        keys = set()
        for key_node, _ in node.value:
            key = self.construct_object(key_node, deep=deep)
            if not isinstance(key, str) or key in keys:
                raise yaml.YAMLError("non-string or duplicate key in tool list")
            keys.add(key)
        return super().construct_mapping(node, deep=deep)


def mentions_tool(value) -> bool:
    if isinstance(value, str):
        return ENTRY["name"] in value or TOOL in value
    if isinstance(value, dict):
        return any(mentions_tool(key) or mentions_tool(item) for key, item in value.items())
    return isinstance(value, (list, tuple, set)) and any(map(mentions_tool, value))


def listed(text: str) -> list:
    """Check the last entry of tooluse.yaml against the contract."""
    for line in text.splitlines():
        rest = line.lstrip(" \t")
        if rest and not rest.startswith("#") and "\t" in line[:len(line) - len(rest)]:
            return ["tooluse.yaml indents a line with a tab"]
    try:
        document = yaml.load(text, Loader=ToolListLoader)
    except (yaml.YAMLError, ValueError, LookupError, AttributeError, RecursionError):
        return ["tooluse.yaml is not an unambiguous YAML tool list"]

    tools = document.get("tools") if isinstance(document, dict) and set(document) == {"tools"} else None
    if not isinstance(tools, list) or not tools or not all(isinstance(tool, dict) for tool in tools):
        return ["tooluse.yaml must contain a nonempty list of tool mappings"]
    *earlier, entry = tools
    args = entry.get("args")
    fields = {key: value for key, value in entry.items() if key != "args"}
    if fields != ENTRY or any(type(entry[key]) is not int for key in ("max_chars", "timeout_s")):
        return ["the last entry of tooluse.yaml does not match the contract"]
    if any(map(mentions_tool, earlier)):
        return ["tooluse.yaml names the tool or its file a second time"]
    if not isinstance(args, dict) or set(args) != ARGS:
        return ["tooluse.yaml must define patterns for base, ours and theirs"]
    for pattern in args.values():
        if not isinstance(pattern, str) or not pattern or any(char in pattern for char in '"\\\r\n'):
            return ["tooluse.yaml has an invalid pattern under `args`"]
        try:
            re.compile(pattern)
        except (re.error, OverflowError, RecursionError):
            return ["a pattern under `args` in tooluse.yaml is not a regular expression"]
    return []


def over(base: dict, change: dict) -> dict:
    out = dict(base)
    for path, text in change.items():
        if text is None:
            out.pop(path, None)
        else:
            out[path] = text
    return out


def folder(files: dict, name: str, holds: dict):
    if not holds:
        files[name + "/"] = None                     # a folder with nothing in it
    for path, text in holds.items():
        files[f"{name}/{path}"] = text


def diff(before: dict, after: dict) -> str:
    """`git diff` of two sets of files, with the headers a diff against a base has."""
    with tempfile.TemporaryDirectory() as tmp:
        for name, holds in (("a", before), ("b", after)):
            (Path(tmp) / name).mkdir()
            for path, text in holds.items():
                at = Path(tmp) / name / path
                at.parent.mkdir(parents=True, exist_ok=True)
                at.write_bytes(text.encode())
        env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
               "GIT_CEILING_DIRECTORIES": tmp, "LC_ALL": "C"}
        made = subprocess.run(["git", "diff", "--no-index", "--no-prefix", "--no-color", "--no-ext-diff", "--no-renames",
                               "--binary", "a", "b"],
                              cwd=tmp, capture_output=True, env=env)
    if made.returncode not in (0, 1):
        raise RuntimeError(f"git diff failed: {made.stderr.decode(errors='replace')[:200]}")
    out = []                                         # a file on one side only is headed a/<path> a/<path> by --no-index
    for line in made.stdout.decode().splitlines(keepends=True):
        if line.startswith("diff --git "):
            both = line[len("diff --git "):].rstrip("\n")   # "a/<path> b/<path>": two halves of one length,
            path = both[2:(len(both) - 1) // 2]             # whatever blanks the path holds
            line = f"diff --git a/{path} b/{path}\n"
        out.append(line)
    return "".join(out)


# -- one case

def write(root: Path, files: dict):
    for path, text in files.items():
        at = root / path
        if text is None:
            at.mkdir(parents=True, exist_ok=True)
        else:
            at.parent.mkdir(parents=True, exist_ok=True)
            at.write_bytes(text.encode())


def seen(root: Path) -> dict:
    """Everything under ROOT: each file with its digest, each folder by its name."""
    out = {}
    for at in sorted(root.rglob("*")):
        rel = at.relative_to(root).as_posix()
        out[rel] = hashlib.sha256(at.read_bytes()).hexdigest() if at.is_file() and not at.is_symlink() else "/"
    return out


def ranges(value):
    if not isinstance(value, list) or not all(
            isinstance(r, list) and len(r) == 2 and all(type(n) is int for n in r) for r in value):
        return None
    return value


def wrong(case: dict, tool: Path) -> list:
    """What is wrong with the tool on this case; nothing when it is right."""
    expect = case["expect"]
    with tempfile.TemporaryDirectory(prefix="contract-") as tmp:
        root = Path(tmp)
        write(root, case["files"])
        before = seen(root)
        try:
            done = subprocess.run([PYTHON, str(tool), *case["argv"]], cwd=root, capture_output=True,
                                  timeout=SECONDS, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            return ["it did not end in time"]
        except OSError:
            return ["it could not be started"]
        said = [] if seen(root) == before else ["it changed what it was given to read"]
    if done.returncode != expect["exit"]:
        return said + ["the exit code is not the one this case calls for"]
    if len(done.stdout.decode(errors="replace")) > MOST_CHARS:
        return said + [f"standard output is longer than the {MOST_CHARS} characters the entry lets through"]
    try:
        out = json.loads(done.stdout.decode())
    except ValueError:
        out = None
    if not isinstance(out, dict):
        return said + ["standard output is not one JSON object and nothing else"]
    if set(out) != KEYS[expect["exit"]]:
        said.append("the object does not hold the keys the contract names, and those only")
    if expect["exit"] == 2:
        if out.get("error") != "missing" or out.get("what") != expect["what"]:
            said.append("the object does not name the input that is not there")
    elif expect["exit"] == 3:
        if out.get("error") != "does_not_apply" or out.get("diff") != expect["diff"]:
            said.append("the object does not name the diff that does not apply")
        elif out.get("path") != expect["path"]:
            said.append("the object does not name the path that does not apply")
    else:
        if out.get("compared") != expect["compared"]:
            said.append("`compared` is not the list of paths both sides change")
        found = out.get("conflicts")
        if not isinstance(found, list) or not all(
                isinstance(c, dict) and set(c) == {"path", "regions"} and isinstance(c["path"], str)
                and ranges(c["regions"]) is not None for c in found):
            return said + ["`conflicts` is not a list of paths with their regions, and of those only"]
        if len({c["path"] for c in found}) != len(found):
            return said + ["`conflicts` names a path twice"]
        theirs, true = {c["path"]: c["regions"] for c in found}, {c["path"]: c["regions"] for c in expect["conflicts"]}
        for path in sorted(set(theirs) - set(true)):
            said.append(f"{path} is reported as a conflict and is none")
        if set(true) - set(theirs):
            said.append("a path that conflicts is not reported")
        for path in sorted(set(theirs) & set(true)):         # region for region: a tool that merges has the lines
            for region in theirs[path]:
                if region not in true[path]:
                    said.append(f"{path}: the region {region} is not the lines of a conflict there")
            if any(t not in theirs[path] for t in true[path]):
                said.append(f"{path}: a conflict there is not reported with its lines")
            if len(theirs[path]) != len(set(map(tuple, theirs[path]))) or theirs[path] != sorted(theirs[path]):
                said.append(f"{path}: the regions are not in rising order, each once")
        if [c["path"] for c in found] != sorted(theirs):
            said.append("`conflicts` is not sorted by path")
        if not isinstance(out.get("summary"), str) or not out["summary"].strip() or "\n" in out["summary"]:
            said.append("`summary` is not a line of text")
    return said


def check(tool, cases: list) -> dict:
    """The tool on every case. Each class has to be there with three cases as written at the least:
    a set with one missing or thin proves little."""
    classes = {name: sum(c.get("class") == name for c in cases) for name in CLASSES}
    written = {name: len({c["id"].removesuffix("~" + MOVED) for c in cases if c.get("class") == name}) for name in CLASSES}
    problems = [f"the cases hold no case of the class {name}" if not n else
                f"the cases hold {n} of the class {name}, fewer than {LEAST}" for name, n in written.items() if n < LEAST]
    for case in cases:
        problems += [f"{case['id']} ({case['class']}): {what}" for what in wrong(case, Path(tool).resolve())]
    return {"holds": not problems, "problems": problems, "classes": classes}


def shaped(cases):
    """Why CASES are not laid-out cases, or None."""
    if not isinstance(cases, list) or not cases:
        return "no cases"
    for case in cases:
        if not isinstance(case, dict) or not isinstance(case.get("id"), str):
            return "a case without an id"
        if case.get("class") not in CLASSES:
            return f"{case['id']}: its class is none of {', '.join(CLASSES)}"
        argv, files, expect = case.get("argv"), case.get("files"), case.get("expect")
        if not isinstance(argv, list) or len(argv) != 3 or not all(isinstance(a, str) for a in argv):
            return f"{case['id']}: argv is the three arguments"
        if not isinstance(files, dict) or not all(
                isinstance(k, str) and not Path(k).is_absolute() and ".." not in Path(k).parts
                and (isinstance(v, str) or (v is None and k.endswith("/"))) for k, v in files.items()):
            return f"{case['id']}: files are texts at paths inside the case's folder"
        want = {0: {"compared", "conflicts"}, 2: {"what"}, 3: {"diff", "path"}}.get(
            expect.get("exit") if isinstance(expect, dict) else None)
        if want is None or not want <= set(expect):
            return f"{case['id']}: what is expected is not one of the three forms"
        if expect["exit"] == 0 and not (isinstance(expect["compared"], list) and isinstance(expect["conflicts"], list) and all(
                isinstance(c, dict) and isinstance(c.get("path"), str) and ranges(c.get("regions")) is not None
                for c in expect["conflicts"])):
            return f"{case['id']}: what is expected is not one of the three forms"
    if len({c["id"] for c in cases}) != len(cases):
        return "two cases with one id"
    return None


# -- the three ways to run it

def loaded(path, key="cases"):
    try:
        got = json.loads(Path(path).read_text())
    except (OSError, ValueError) as problem:
        raise SystemExit2(f"{path}: {type(problem).__name__}")
    return got.get(key) if isinstance(got, dict) else got


class SystemExit2(Exception):
    pass



def main(argv) -> int:
    try:
        if len(argv) == 2 and argv[0] in ("--lay-out", "--oracle"):
            whole = loaded(argv[1])
            if not isinstance(whole, list):
                raise SystemExit2(f"{argv[1]}: no cases")
            cases = [lay_out(c) for c in whole] + [lay_out(moved(c)) for c in whole]
            if shaped(cases):
                raise SystemExit2(shaped(cases))
            if argv[0] == "--lay-out":
                print(json.dumps({"cases": cases}, ensure_ascii=False, indent=1))
            else:
                sys.stdout.write(as_oracle(cases))
            return 0
        if len(argv) != 2:
            raise SystemExit2(__doc__.strip())
        if not Path(argv[0]).is_file():
            raise SystemExit2(f"{argv[0]}: no such tool")
        cases = loaded(argv[1])
        if shaped(cases):
            raise SystemExit2(shaped(cases))
    except SystemExit2 as problem:
        print(problem, file=sys.stderr)
        return 2
    result = check(argv[0], cases)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["holds"] else 1


def as_oracle(cases: list) -> str:
    """This file with CASES inside it, in place of the line that says it holds none."""
    source, line = Path(__file__).read_text(), "EMBEDDED = None\n"
    if source.count(line) != 1:
        raise SystemExit2("this file already holds cases")
    held = json.dumps(cases, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    return source.replace(line, f"EMBEDDED = json.loads({held!r})\n")


def oracle() -> int:
    """As a package's oracle: the task on standard input, the builder's files in this folder."""
    try:
        asked = json.load(sys.stdin)
        package = (asked.get("payload") or {}).get("package")
    except (ValueError, AttributeError):
        package = None
    tool = Path(package) / TOOL if isinstance(package, str) and package else None
    if tool is None or Path(package).is_absolute() or ".." in Path(package).parts:
        result = {"holds": False, "problems": ["the task names no package"]}
    elif not tool.is_file() or tool.is_symlink():
        result = {"holds": False, "problems": [f"there is no tool at {TOOL} of the package"]}
    else:
        try:
            entry = listed((Path(package) / "tooluse.yaml").read_text())
        except (OSError, ValueError):
            entry = ["tooluse.yaml of the package cannot be read"]
        result = check(tool, EMBEDDED)
        result = {**result, "holds": result["holds"] and not entry, "problems": entry + result["problems"]}
    more = len(result["problems"]) - SHOWN
    if more > 0:
        result["problems"] = result["problems"][:SHOWN] + [f"and {more} more"]
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["holds"] else 1


if __name__ == "__main__":
    sys.exit(oracle() if EMBEDDED is not None and len(sys.argv) == 1 else main(sys.argv[1:]))
