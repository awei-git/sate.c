"""`gh api` as tools/queue_watch.py calls it, against the GitHub of services.py: its port is in GH_HERE."""
import json
import os
import sys
import urllib.request

_, _, method, path, *more = sys.argv[2:]    # after "gh api": --method METHOD PATH
call = urllib.request.Request(f"http://127.0.0.1:{os.environ['GH_HERE']}/{path}", method=method,
                              data=sys.stdin.buffer.read() if "--input" in more else None,
                              headers={"Authorization": f"token {os.environ['GH_TOKEN']}"})
with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(call, timeout=30) as answer:
    said = json.loads(answer.read())
print(json.dumps([said] if "--slurp" in more else said))
