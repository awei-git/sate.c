import json
import shutil
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path.cwd() / "tests"))
from conftest import build, projects, recorded  # noqa: F401
from test_tree import (TASK, TELLER, NOTE, answer, change, case_world, handed_on,
                       prompt_alone, proposed, promoted, run)
from sate import tree


def test_explicitly_protected_prompt_survives_tree_approval(projects, tmp_path):
    target = projects / "tree-target"
    human = target / "human.yaml"
    human.write_text(human.read_text().replace("protected: [criteria]", "protected: [criteria, prompts]"))
    prompt = target / "agents/teller.yaml"
    before = yaml.safe_load(prompt.read_text())["act"]["prompt"]
    files = change(projects, {"tree/target/agents/teller.yaml":
                             lambda text: text.replace("do not guess", "use lines.count")})
    system, out = run(projects, tmp_path, [files])
    assert "prompts" in system.hurm.human.protected
    assert yaml.safe_load(prompt.read_text())["act"]["prompt"] == before
    assert "promote" not in out.stages
    assert any("agents/teller.yaml: the agent's prompt is protected" in entry.get("problem", [])
               for entry in system.hurm.runtime.logged("blocked"))


def test_owner_prompt_edit_on_other_agent_is_preserved(projects, tmp_path):
    from test_tree import with_tuner, change_with_tuner
    target = with_tuner(projects)
    world = case_world(tmp_path / "w", None, {"world": NOTE})
    system = build(target, tmp_path / "s", replies={
        "teller": TELLER.copy(), "smith": {"smith": [{"files": change_with_tuner(projects)}]}},
        answers={}, world=world)
    tuner = target / "agents/tuner.yaml"
    tuner.write_text(tuner.read_text().replace("Propose the teller", "Carefully propose the teller"))
    edited = tuner.read_bytes()
    assert b"Carefully" in edited
    result = system.run(dict(TASK))
    assert "promote" in result.stages, result.detail
    answer(system)
    decision = system.fix()[0]
    assert decision["adopted"] is True
    assert "agents/tuner.yaml" not in decision["files"]
    assert tuner.read_bytes() == edited
