"""Adopt into the organization: a change adopted for a system two levels down re-pins each caller on
the way up (`adopt --into TOP`), only when every level still builds and passes its regression; and
a case kept two levels down maps to the system it belongs to (`place`). One owner for the chain."""
import hashlib
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / "evolver"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import evolver_tools  # noqa: E402
from test_systems import _outer  # noqa: E402

from satec.build import build  # noqa: E402
from satec.package import refresh  # noqa: E402

CHAIN = ("systems", "front-desk", "systems", "refund-desk")


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _tree(root):
    """Every file under ROOT by its sha256: to say a directory is byte for byte as it was."""
    return {str(f.relative_to(root)): _sha(f) for f in sorted(Path(root).rglob("*"))
            if f.is_file() and "__pycache__" not in f.parts}


def _pin(caller, name):
    return next(x["index"]["sha256"] for x in json.loads((caller / "project.json").read_text())["tooluse"]["systems"]
                if x["name"] == name)


def _approved(tmp_path, top, re_pins=("front-desk", "outer")):
    """refund-desk, two doors down, with one more line in its judge prompt: tried, approved."""
    doc = top.joinpath(*CHAIN)
    tried = tmp_path / "tried"
    shutil.copytree(doc, tried)
    prompt = tried / "prompts" / "judge.md"
    prompt.write_text(prompt.read_text() + "\nOne more line.\n")
    refresh(tried)
    files = {n: _sha(tried / n) for n in evolver_tools.started_from(tried)
             if not (doc / n).is_file() or _sha(doc / n) != _sha(tried / n)}     # every file the change touched
    trial = {"target": "doc", "doc": str(tried), "files": files, "change": "one more line",
             "sha256": hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest(),
             "base": evolver_tools.started_from(doc), **({"re_pins": list(re_pins)} if re_pins else {})}
    return {"lifecycle": {"status": "delivered"},
            "payload": {"trial": trial, "approval": {"choice": "approve", "by": "owner"}}}


def test_a_case_two_levels_down_maps_to_its_system_and_its_callers():
    got = evolver_tools.place("/s/STATE/systems/front-desk/systems/refund-desk/evolution/candidates/c1.json",
                              "/o/TOP", "/o/TOP-built")
    assert got == {"path": ["front-desk", "refund-desk"], "doc": "/o/TOP/systems/front-desk/systems/refund-desk",
                   "built": "/o/TOP-built/systems/front-desk/systems/refund-desk"}
    top = evolver_tools.place("/s/STATE/evolution/candidates/c1.json", "/o/TOP", "/o/TOP-built")
    assert top == {"path": [], "doc": "/o/TOP", "built": "/o/TOP-built"}


def test_the_callers_of_a_system_in_place_are_found_nearest_first_and_none_for_a_copy(tmp_path):
    _outer(tmp_path)
    top = tmp_path / "outer"
    assert evolver_tools.callers(top.joinpath(*CHAIN)) == [top / "systems" / "front-desk", top]
    copy = tmp_path / "refund-desk"                       # taken out of the organization
    shutil.copytree(top.joinpath(*CHAIN), copy)
    assert evolver_tools.callers(copy) == []


def test_adopt_into_the_top_re_pins_both_callers_and_the_top_builds(tmp_path, capsys):
    built_top, _ = _outer(tmp_path)
    top = tmp_path / "outer"
    doc, built = top.joinpath(*CHAIN), built_top.joinpath(*CHAIN)
    before = {"front-desk": _pin(top / "systems" / "front-desk", "refund-desk"), "outer": _pin(top, "front-desk")}
    got = evolver_tools.adopt(_approved(tmp_path, top), doc, built, into=top)
    assert got["adopted"]
    assert [(x["caller"], x["file"], x["old"]) for x in got["repinned"]] == [
        ("front-desk", "systems/refund-desk/project.json", before["front-desk"]),
        ("outer", "systems/front-desk/project.json", before["outer"])]
    assert _pin(top / "systems" / "front-desk", "refund-desk") == _sha(doc / "project.json") == got["repinned"][0]["new"]
    assert _pin(top, "front-desk") == _sha(top / "systems" / "front-desk" / "project.json") == got["repinned"][1]["new"]
    printed = capsys.readouterr().out
    assert f"front-desk now pins systems/refund-desk/project.json at {got['repinned'][0]['new']}" in printed
    r = build(top, tmp_path / "check")
    assert r["built"] and all(o for _, o, _ in r["checks"] + r["regression"])
    assert "One more line." in (built_top.joinpath(*CHAIN) / "project.json").read_text()   # the built top too


def test_a_caller_that_fails_with_the_new_version_leaves_the_organization_byte_for_byte_as_it_was(tmp_path, monkeypatch):
    built_top, _ = _outer(tmp_path)
    top = tmp_path / "outer"
    doc, built = top.joinpath(*CHAIN), built_top.joinpath(*CHAIN)
    before = _tree(top), _tree(built_top)
    import satec.build as B
    real = B.build

    def failing(pkg, out, *a, **k):          # front-desk's own regression fails with the new refund-desk
        r = real(pkg, out, *a, **k)
        if Path(pkg).name == "front-desk":
            r["regression"] = [(c, False if c == "front-calls-refunds" else o, w) for c, o, w in r["regression"]]
        return r
    monkeypatch.setattr(B, "build", failing)
    got = evolver_tools.adopt(_approved(tmp_path, top), doc, built, into=top)
    assert not got["adopted"] and got["repinned"] == []      # all or nothing: the system is put back too
    assert got["re_pin_failed"] == {"level": "front-desk", "cases": ["front-calls-refunds"]}
    assert (_tree(top), _tree(built_top)) == before


def test_adopt_into_refuses_callers_the_approval_did_not_name(tmp_path):
    import pytest
    built_top, _ = _outer(tmp_path)
    top = tmp_path / "outer"
    before = _tree(top), _tree(built_top)
    with pytest.raises(ValueError, match="the approval covered re-pinning no caller"):
        evolver_tools.adopt(_approved(tmp_path, top, re_pins=None), top.joinpath(*CHAIN),
                            built_top.joinpath(*CHAIN), into=top)
    assert (_tree(top), _tree(built_top)) == before                  # refused before any file was written
    assert not (tmp_path / "outer.before-evolve").exists()


def test_adopt_without_into_writes_the_system_alone_as_before(tmp_path):
    built_top, _ = _outer(tmp_path)
    top = tmp_path / "outer"
    caller = (top / "systems" / "front-desk" / "project.json").read_text()
    got = evolver_tools.adopt(_approved(tmp_path, top), top.joinpath(*CHAIN), built_top.joinpath(*CHAIN))
    assert got["adopted"] and "repinned" not in got
    assert "One more line." in (top.joinpath(*CHAIN) / "prompts" / "judge.md").read_text()
    assert (top / "systems" / "front-desk" / "project.json").read_text() == caller


def test_the_trial_of_a_system_in_place_lists_the_callers_adopting_it_re_pins(tmp_path, monkeypatch):
    """The owner is asked once, and the question says which callers the approval re-pins."""
    _outer(tmp_path)
    top = tmp_path / "outer"
    monkeypatch.setattr(evolver_tools, "_sandbox", lambda argv, root: None)
    monkeypatch.setattr(evolver_tools, "_replay_part", lambda **kw: {"sha256": "x", "failed": [], "built": True,
                                                                      "needs_live_trial": False})
    cand = tmp_path / "c.json"
    cand.write_text("{}")
    t = evolver_tools.try_change(tmp_path / "w", top.joinpath(*CHAIN), "p", cand, tmp_path / "b")
    assert t["re_pins"] == ["front-desk", "outer"] and t["adopting"] == "adopting this re-pins: front-desk, outer"
    alone = tmp_path / "refund-desk"
    shutil.copytree(top.joinpath(*CHAIN), alone)
    assert "re_pins" not in evolver_tools.try_change(tmp_path / "w2", alone, "p", cand, tmp_path / "b")
