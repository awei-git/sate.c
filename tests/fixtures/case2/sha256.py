import hashlib
import json
import sys
from pathlib import Path

if len(sys.argv) != 2:
    print(json.dumps({"error": "usage"}))
    sys.exit(2)
path = sys.argv[1]
if not Path(path).is_file():
    print(json.dumps({"error": "missing", "what": path}))
    sys.exit(2)
data = Path(path).read_bytes()
print(json.dumps({"path": path, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}))
