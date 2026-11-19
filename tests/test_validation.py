import numpy as np
import pytest

from duckfight.validation import validate_policy
from test_policy import make_policy


def test_validation_checks_contract_and_actual_finite_inference(tmp_path):
    report = validate_policy(make_policy(tmp_path / "valid.onnx", width=72,
        metadata={"duckfight_contract": "sumo_v1"}))
    assert report["valid"] and report["input"] == [1, 72]
    assert report["contract"] == "sumo_v1"


def test_validation_rejects_nonfinite_output(tmp_path):
    path = make_policy(tmp_path / "bad.onnx", values=np.full((1, 14), np.nan, np.float32))
    with pytest.raises(ValueError, match="finite"):
        validate_policy(path)
