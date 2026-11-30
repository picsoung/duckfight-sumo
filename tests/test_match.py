import json
from dataclasses import replace

import pytest
from test_policy import make_policy

from duckfight.config import Rules
from duckfight.engine import Duel
from duckfight.match import load_replay, play_match
from duckfight.policy import PolicySpec
from duckfight.referee import Verdict


def test_bounded_draw_swaps_sides_and_saves_self_contained_replay(robot_dir, tmp_path):
    output = tmp_path / "match"
    result = play_match(
        robot_dir,
        (PolicySpec(), PolicySpec()),
        Rules(time_limit=0.04, settle=0, max_rounds=3),
        7,
        output,
    )
    assert result["status"] == "draw"
    assert result["winner"] is None
    assert result["score"] == [0, 0]
    assert [r["entrants_by_side"] for r in result["rounds"]] == [(0, 1), (1, 0), (0, 1)]
    assert len({r["seed"] for r in result["rounds"]}) == 3
    model, frames = load_replay(output / "round-1.npz")
    assert model.nu == 28
    assert frames["qpos"].shape[1] == model.nq
    assert frames["poses"].shape[1:] == (model.nbody, 7)
    assert json.loads((output / "status.json").read_text())["status"] == "draw"
    with pytest.raises(FileExistsError):
        play_match(robot_dir, (PolicySpec(), PolicySpec()), Rules(), 7, output)


def test_wins_are_assigned_to_entrants_after_side_swaps(robot_dir, tmp_path, monkeypatch):
    original_run = Duel.run

    def west_wins(self):
        return replace(original_run(self), verdict=Verdict(0, "ringout"))

    monkeypatch.setattr(Duel, "run", west_wins)
    result = play_match(
        robot_dir,
        (PolicySpec(), PolicySpec()),
        Rules(time_limit=0.02, settle=0),
        7,
        tmp_path / "win",
    )
    assert result["score"] == [2, 1]
    assert result["winner"] == 0
    assert len(result["rounds"]) == 3


def test_solver_fault_voids_match_instead_of_awarding_win(robot_dir, tmp_path, monkeypatch):
    original_run = Duel.run
    monkeypatch.setattr(
        Duel,
        "run",
        lambda self: replace(original_run(self), verdict=Verdict(None, "simulation_fault")),
    )
    result = play_match(
        robot_dir,
        (PolicySpec(), PolicySpec()),
        Rules(time_limit=0.02, settle=0),
        7,
        tmp_path / "void",
    )
    assert result["status"] == "void"
    assert result["winner"] is None
    assert len(result["rounds"]) == 1


def test_input_policy_is_frozen_before_any_round(robot_dir, tmp_path, monkeypatch):
    import hashlib

    import numpy as np

    original = make_policy(tmp_path / "entrant.onnx", metadata={"duckfight_tactic": "counter"})
    expected_hash = hashlib.sha256(original.read_bytes()).hexdigest()
    run = Duel.run

    def mutate_input_after_round(self):
        result = run(self)
        make_policy(original, values=np.ones((1, 14), dtype=np.float32))
        return result

    monkeypatch.setattr(Duel, "run", mutate_input_after_round)
    directory = tmp_path / "frozen"
    summary = play_match(
        robot_dir, (PolicySpec(str(original)), PolicySpec()), Rules(time_limit=0.02), 1, directory
    )
    assert summary["policies"][0]["sha256"] == expected_hash
    assert summary["policies"][0]["name"] == "entrant"
    assert hashlib.sha256((directory / "policies/a.onnx").read_bytes()).hexdigest() == expected_hash
    for round_result in summary["rounds"]:
        with np.load(directory / round_result["replay"], allow_pickle=False) as replay:
            assert not replay["actions"].any()
