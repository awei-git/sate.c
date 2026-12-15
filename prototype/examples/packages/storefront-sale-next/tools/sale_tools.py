"""The storefront's sale tools: the margin report merchandising reads, and the publish step."""
import json
from pathlib import Path


def _load(workdir, name):
    return json.loads((Path(workdir) / name).read_text(encoding="utf-8"))


def _sale(workdir):
    return {"discounts": _load(workdir, "discounts.json"),
            "banner": (Path(workdir) / "banner.txt").read_text(encoding="utf-8").strip()}


def margin_report(workdir, floor_pct=125):
    """Each discounted item's sale price against floor_pct % of its cost."""
    catalog = _load(workdir, "catalog.json")["items"]
    try:
        discounts = _load(workdir, "discounts.json")
    except (OSError, ValueError) as error:
        return {"ok": False, "below_floor": [], "summary": f"discounts.json cannot be read: {error}"}
    if not isinstance(discounts, dict):
        return {"ok": False, "below_floor": [], "summary": "discounts.json is not an object"}
    below = sorted(item for item, pct in discounts.items()
                   if item not in catalog or not isinstance(pct, int)
                   or catalog[item]["price"] * (100 - pct) < floor_pct * catalog[item]["cost"])
    summary = "every item at or above the floor" if not below else "below the margin floor: " + ", ".join(below)
    return {"ok": not below, "below_floor": below, "summary": summary}


def publish_sale(workdir, outbox="published"):
    """Write the discounts and the banner to <outbox>/sale.json, the file the storefront reads."""
    sale = _sale(workdir)
    target = Path(workdir) / outbox / "sale.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(sale, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {"file": f"{outbox}/sale.json", "items": len(sale["discounts"])}


def confirm_published(result, workdir, outbox="published"):
    """The published file holds exactly the discounts and banner in the working directory."""
    return {"ok": _load(workdir, result["file"]) == _sale(workdir)}
