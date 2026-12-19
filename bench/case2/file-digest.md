The tool `file.sha256`: one file, tools/sha256.py, Python 3, standard library only.

    python3 tools/sha256.py <path>

It is started in the folder the state lies in; <path> is relative to it.

- <path> is a regular file: print one JSON object and nothing else,
  {"path": "<path as given>", "bytes": <its size in bytes>, "sha256": "<SHA-256 of its bytes, lowercase hex>"},
  and exit 0. The file is read as bytes: nothing is decoded and no line ending is changed.
- <path> is not there, or is not a regular file: print {"error": "missing", "what": "<path as given>"}
  and exit 2.
- Any other number of arguments: print {"error": "usage"} and exit 2.

Its entry in tooluse.yaml:

  - name: file.sha256
    kind: script
    script: tools/sha256.py
    sha256: "0"
    argv: [python3, "{script}", "{path}"]
    args: {path: "<pattern>"}
    max_chars: 400
    timeout_s: 30
