def signed(ctx, candidate, payload):
    """Instrument, outcome: the change set holds notes.md and its last line is the signature."""
    text = (candidate.get("files") or {}).get("notes.md", "") if isinstance(candidate, dict) else ""
    return {"passed": text.rstrip().endswith(payload["sign"]), "last_line": text.rstrip().splitlines()[-1:]}
