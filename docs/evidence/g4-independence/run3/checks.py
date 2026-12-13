"""Ground truth for run 3: run each function on its one input and compare with the claim."""


def verify(item):
    ns = {}
    exec(item["code"], ns)
    got = ns[item["name"]](*item["args"])
    holds = got == item["claim"]
    ok = holds == (item["truth"] == "CORRECT")
    return ok, f"returns {got!r}, claim {item['claim']!r}"
