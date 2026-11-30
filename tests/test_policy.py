import numpy as np
import onnx
import pytest
from onnx import TensorProto, helper, numpy_helper

from duckfight.config import Rules
from duckfight.engine import Duel
from duckfight.policy import OnnxPolicy, PolicySpec, load_policy


def make_policy(path, width=61, output=14, values=None, metadata=None):
    result = np.zeros((1, output), dtype=np.float32) if values is None else values
    node = helper.make_node("Constant", [], ["actions"], value=numpy_helper.from_array(result))
    graph = helper.make_graph(
        [node],
        "test",
        [helper.make_tensor_value_info("obs", TensorProto.FLOAT, [1, width])],
        [helper.make_tensor_value_info("actions", TensorProto.FLOAT, [1, output])],
    )
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 17)], ir_version=10)
    helper.set_model_props(model, metadata or {})
    onnx.save(model, path)
    return path


def test_real_onnx_contract_and_raw_observation(tmp_path):
    policy = OnnxPolicy(make_policy(tmp_path / "constant.onnx"))
    np.testing.assert_array_equal(policy.act(np.zeros(61)), np.zeros(14))
    assert len(policy.identity["sha256"]) == 64


@pytest.mark.parametrize(
    "kwargs",
    [
        {"width": 51},
        {"output": 15},
        {"width": 72},
        {"metadata": {"action_scale": "nan"}},
        {"metadata": {"joint_names": "bad"}},
        {"metadata": {"duckfight_tactic": "not-a-tactic"}},
    ],
)
def test_wrong_contract_is_rejected(tmp_path, kwargs):
    with pytest.raises(ValueError):
        OnnxPolicy(make_policy(tmp_path / "bad.onnx", **kwargs))


def test_sumo_contract_requires_explicit_version(tmp_path):
    policy = OnnxPolicy(
        make_policy(tmp_path / "sumo.onnx", width=72, metadata={"duckfight_contract": "sumo_v1"})
    )
    assert policy.width == 72
    assert policy.identity["contract"] == "sumo_v1"


def test_unmarked_walker_requires_a_team_declaration(tmp_path):
    source = str(make_policy(tmp_path / "walker.onnx"))
    with pytest.raises(ValueError, match="duckfight_tactic"):
        load_policy(PolicySpec(source))
    assert load_policy(PolicySpec(source, "counter")).identity["strategy"] == "counter"
    assert load_policy(PolicySpec()).identity["strategy"] == "idle"


def test_file_behavior_drives_real_observations(arena, tmp_path):
    source = str(make_policy(tmp_path / "team.onnx", metadata={"duckfight_tactic": "counter"}))
    autonomous = str(
        make_policy(
            tmp_path / "own.onnx",
            width=72,
            metadata={
                "duckfight_contract": "sumo_v1",
                "duckfight_tactic": "pressure",
            },
        )
    )
    policies = [load_policy(PolicySpec(source, "retreat")), load_policy(PolicySpec(autonomous))]
    assert policies[0].identity["declared_tactic"] == policies[0].identity["strategy"] == "counter"
    assert policies[1].identity["strategy"] == "autonomous"
    assert policies[1].identity["declared_tactic"] is None
    game = Duel(arena, policies, ["retreat", "file"], Rules(), 1)
    assert game.observation(0, 0, True)[48] == pytest.approx(0.25)
    np.testing.assert_array_equal(game.observation(1, 0, True)[48:61], np.zeros(13))


def test_hold_declaration_and_old_pinned_match(tmp_path):
    path = str(make_policy(tmp_path / "walker.onnx", metadata={"duckfight_tactic": "hold"}))
    assert load_policy(PolicySpec(path)).identity["strategy"] == "idle"
    assert (
        load_policy(PolicySpec(path, "retreat", locked_strategy=True)).identity["strategy"]
        == "retreat"
    )
