"""Check the same policy loader and inference path used by a real match."""

import time
from pathlib import Path

import numpy as np

from .policy import OnnxPolicy, resolve_strategy


def validate_policy(path: Path, *, team: bool = False) -> dict:
    if path.stat().st_size > 32 * 1024 * 1024:
        raise ValueError("Policy files must be 32 MiB or smaller")
    policy = OnnxPolicy(path)
    if team:
        policy.identity["strategy"] = resolve_strategy(policy.identity, "file")
    obs = np.zeros(policy.width, dtype=np.float32)
    obs[5] = -1
    if policy.width == 72:
        obs[61], obs[66], obs[69], obs[70], obs[71] = 0.5, 1, 0.5, 1, 1
    started = time.perf_counter()
    try:
        action = policy.act(obs)
    except Exception as error:
        raise ValueError(f"Policy test inference failed: {error}") from error
    elapsed = time.perf_counter() - started
    if action.shape != (14,) or not np.isfinite(action).all():
        raise ValueError("Expected 14 finite actions")
    return {
        **policy.identity,
        "input": [1, policy.width],
        "output": [1, 14],
        "test_inference_ms": round(elapsed * 1000, 3),
        "valid": True,
        "note": "Compatibility smoke test; run a physics evaluation before submitting.",
    }
