"""Tool of portfolio-drift: saves what the next run compares with."""
import csv
import io
import json
from fractions import Fraction
from pathlib import Path

REAL_ESTATE = "不动产"
THRESHOLD = Fraction(5)


def _over(workdir):
    base = Path(workdir)
    text = (base / "positions.csv").read_bytes().decode("utf-8-sig")
    totals = {}
    for row in csv.DictReader(io.StringIO(text)):
        cls = row["class"].strip()
        if cls == REAL_ESTATE:
            continue
        totals[cls] = totals.get(cls, Fraction(0)) + Fraction(row["market_value"].strip())
    raw = json.loads((base / "targets.json").read_text(encoding="utf-8-sig"))
    targets = {k: Fraction(str(v)) for k, v in raw.items() if k != REAL_ESTATE}
    total = sum(totals.values(), Fraction(0))
    if total <= 0:
        raise ValueError("the market value outside real estate is not positive")
    over = sorted(c for c in set(totals) | set(targets)
                  if abs(100 * totals.get(c, Fraction(0)) / total - targets.get(c, Fraction(0))) > THRESHOLD)
    return text.splitlines(), over


def check_input(workdir):
    """Input check: refuse positions.csv or targets.json that cannot be computed from."""
    base = Path(workdir)
    problems = []
    try:
        text = (base / "positions.csv").read_bytes().decode("utf-8-sig")
    except (OSError, UnicodeDecodeError) as e:
        return {"ok": False, "summary": f"positions.csv 无法读取：{e}"}
    reader = csv.DictReader(io.StringIO(text))
    fields = [f.strip() for f in (reader.fieldnames or [])]
    missing = [c for c in ("asset", "class", "market_value") if c not in fields]
    if missing:
        return {"ok": False, "summary": "positions.csv 缺少列：" + "、".join(missing)}
    total = Fraction(0)
    for row in reader:
        line = reader.line_num
        asset = (row.get("asset") or "").strip() or "（无名称）"
        cls = (row.get("class") or "").strip()
        raw = (row.get("market_value") or "").strip()
        if not cls:
            problems.append(f"positions.csv 第 {line} 行（{asset}）的 class 为空")
        try:
            value = Fraction(raw)
        except (ValueError, ZeroDivisionError):
            shown = "为空" if not raw else f"不是数字（{raw}）"
            problems.append(f"positions.csv 第 {line} 行（{asset}）的 market_value {shown}")
            continue
        if cls != REAL_ESTATE:
            total += value
    try:
        raw_targets = json.loads((base / "targets.json").read_text(encoding="utf-8-sig"))
        if not isinstance(raw_targets, dict):
            raise ValueError("顶层不是类别到占比的对象")
        for k, v in raw_targets.items():
            try:
                Fraction(str(v))
            except (ValueError, ZeroDivisionError):
                problems.append(f"targets.json 中 {k} 的目标占比不是数字（{v}）")
    except (OSError, ValueError) as e:
        problems.append(f"targets.json 无法读取：{e}")
    if not problems and total <= 0:
        problems.append("positions.csv 中不动产以外的市值合计不是正数")
    if problems:
        return {"ok": False, "summary": "输入文件有问题，没有调用模型：" + "；".join(problems)}
    return {"ok": True, "summary": "positions.csv 和 targets.json 可以计算"}


def save_state(workdir):
    """Record today's over-limit classes and positions lines, unless positions.csv is not new."""
    path = Path(workdir) / "state.json"
    state = json.loads(path.read_text(encoding="utf-8"))
    lines, over = _over(workdir)
    if state.get("positions_lines") and state["positions_lines"] == lines:
        return {"changed": False, "state": state}
    new = {"over": over, "positions_lines": lines}
    path.write_text(json.dumps(new, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {"changed": True, "state": new}


def confirm_state(result, workdir):
    """state.json holds what the tool reported, and when it changed, today's computation."""
    on_disk = json.loads((Path(workdir) / "state.json").read_text(encoding="utf-8"))
    if on_disk != result["state"]:
        return {"ok": False}
    if result["changed"]:
        lines, over = _over(workdir)
        return {"ok": on_disk == {"over": over, "positions_lines": lines}}
    return {"ok": True}
