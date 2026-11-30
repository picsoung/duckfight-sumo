import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pytest

from duckfight.policy import OnnxPolicy

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))
from examples.make_fighter import compose
from examples.train_fighter import fitness, parser, train


def test_distributed_starter_matches_manifest_and_rebuilds_from_shared_parameters(tmp_path):
    directory = ROOT / "examples/baselines"
    manifest = json.loads((directory / "manifest.json").read_text())
    walker = ROOT / "src/duckfight/assets/baselines" / manifest["walker"]
    starter = directory / manifest["policy"]
    assert hashlib.sha256(walker.read_bytes()).hexdigest() == manifest["walker_sha256"]
    assert hashlib.sha256(starter.read_bytes()).hexdigest() == manifest["sha256"]
    values = json.loads((directory / manifest["parameters"]).read_text())
    rebuilt = compose(walker, tmp_path / "rebuilt.onnx", **values)
    assert rebuilt.read_bytes() == starter.read_bytes()
    assert OnnxPolicy(starter).identity["contract"] == manifest["contract"]


def test_parameterized_export_matches_frozen_walker_on_observations(tmp_path):
    walker = ROOT / "src/duckfight/assets/baselines/alpha_walking.onnx"
    output = compose(
        walker,
        tmp_path / "fighter.onnx",
        speed=0.35,
        edge_margin=0.18,
        turn_gain=1.3,
        turn_limit=0.9,
        alignment_floor=0.15,
    )
    original, combined = OnnxPolicy(walker), OnnxPolicy(output)
    rng = np.random.default_rng(1)
    for tx, ty, margin, cx, cy in [
        (0.5, 0.1, 0.3, -0.1, 0.1),
        (-0.2, -0.3, 0.3, 0, 0),
        (0.5, 0.2, 0.05, 0.2, -0.4),
        (0, 0, 0.2, 0, 0),
        (0.02, 0, 0.3, 0, 0),
    ]:
        obs = rng.normal(0, 0.1, 72).astype(np.float32)
        obs[3:6] = [0, 0, -1]
        obs[61:63], obs[67:69], obs[69] = [tx, ty], [cx, cy], margin
        if margin < 0.18:
            tx, ty = cx, cy
        command = np.zeros(13, np.float32)
        command[2] = (
            (0.9 if ty >= 0 else -0.9) if tx < 0 else np.clip(1.3 * ty / (abs(tx) + 0.1), -0.9, 0.9)
        )
        command[0] = (
            0 if tx < 0 else 0.35 * np.clip(tx / np.sqrt(tx * tx + ty * ty + 1e-8), 0.15, 1)
        )
        expected = original.act(np.concatenate([obs[:48], command]))
        np.testing.assert_allclose(combined.act(obs), expected, atol=1e-6)
    assert combined.width == 72 and combined.scale == original.scale


@pytest.mark.parametrize(
    "field,value",
    [("turn_gain", float("nan")), ("edge_margin", -1), ("turn_limit", 10), ("alignment_floor", 2)],
)
def test_invalid_tactical_parameters_do_not_write_policy(tmp_path, field, value):
    out = tmp_path / "invalid.onnx"
    with pytest.raises(ValueError):
        compose(Path("unused.onnx"), out, **{field: value})
    assert not out.exists()


def test_held_out_seed_overlap_is_rejected_before_creating_run(tmp_path):
    out = tmp_path / "training"
    args = parser().parse_args(["--train-seeds", "1", "--test-seeds", "1", "--output", str(out)])
    with pytest.raises(ValueError, match="disjoint"):
        train(args)
    assert not out.exists()


def test_faults_and_voids_cannot_become_a_training_success():
    report = {
        "bouts": [{"reason": "ringout"}],
        "voids": 0,
        "wins": [1, 0],
        "draws": 0,
        "contact_bouts": 1,
    }
    assert fitness(report) == (1, 1)
    report["voids"] = 1
    assert fitness(report)[0] < 0
    report["voids"] = 0
    report["bouts"][0]["reason"] = "policy_fault"
    assert fitness(report)[0] < 0


def test_small_cpu_search_exports_and_tests_a_real_policy(tmp_path):
    out = tmp_path / "training"
    args = parser().parse_args(
        [
            "--generations",
            "1",
            "--population",
            "4",
            "--workers",
            "1",
            "--time-limit",
            "0.02",
            "--train-seeds",
            "1",
            "--test-seeds",
            "101",
            "--output",
            str(out),
        ]
    )
    summary = train(args)
    assert summary["validation"]["valid"]
    assert summary["validation"]["input"] == [1, 72]
    assert summary["best_held_out"]["seeds"] == [101]
    assert len(summary["best_held_out"]["bouts"]) == 2
    assert (out / "initial.onnx").is_file() and (out / "best.onnx").is_file()
    assert (out / "training.json").is_file()
    assert (out / "parameters.json").is_file()


def test_small_search_can_use_the_stationary_introductory_opponent(tmp_path):
    args = parser().parse_args(
        [
            "--generations",
            "1",
            "--population",
            "4",
            "--workers",
            "1",
            "--time-limit",
            "0.02",
            "--train-seeds",
            "1",
            "--test-seeds",
            "101",
            "--opponent",
            "hold",
            "--output",
            str(tmp_path / "hold"),
        ]
    )
    summary = train(args)
    assert summary["opponent_sha256"] == "builtin:hold"
    assert summary["best_held_out"]["policies"][1]["source"] == "builtin:hold"
