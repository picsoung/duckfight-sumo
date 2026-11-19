import importlib.util
from pathlib import Path

import numpy as np

from duckfight.policy import OnnxPolicy


def test_combined_file_embeds_walker_and_preserves_inference(tmp_path):
    root = Path(__file__).parents[1]
    spec = importlib.util.spec_from_file_location("make_fighter", root / "examples/make_fighter.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    walker = root / "src/duckfight/assets/baselines/alpha_walking.onnx"
    output = module.compose(walker, tmp_path / "fighter.onnx")
    original, combined = OnnxPolicy(walker), OnnxPolicy(output)
    assert combined.width == 72 and combined.scale == original.scale
    for x, y, margin, cx, cy in [(0.5, 0.1, 0.5, 0, 0), (-0.2, -0.3, 0.5, 0, 0),
                                   (0.5, 0, 0.05, -0.2, 0.1)]:
        obs = np.zeros(72, np.float32)
        obs[5] = -1
        obs[61:63], obs[67:69], obs[69] = [x, y], [cx, cy], margin
        tx, ty = (cx, cy) if margin < 0.12 else (x, y)
        command = np.zeros(13, np.float32)
        command[0] = 0 if tx < 0 else 0.45
        command[2] = (2 if ty >= 0 else -2) if tx < 0 else np.clip(3 * ty / (abs(tx) + 0.1), -2, 2)
        expected = original.act(np.concatenate([obs[:48], command]))
        np.testing.assert_allclose(combined.act(obs), expected, atol=1e-6)
