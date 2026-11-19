import numpy as np
import onnx
import pytest
from onnx import TensorProto, helper, numpy_helper

from duckfight.policy import OnnxPolicy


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
