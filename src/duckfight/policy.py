"""Frozen ONNX policies, their contracts, and simple locomotion commanders."""

import hashlib
import math
from dataclasses import dataclass
from pathlib import Path
from threading import Timer
from typing import ClassVar

import numpy as np
import onnxruntime as ort

from .config import HOME, JOINT_NAMES

TACTICS = {
    "pressure": "Pressure · close in & push",
    "counter": "Counter · measured approach",
    "chase": "Chase · direct approach",
    "retreat": "Retreat · turn away",
    "idle": "Hold position",
}
STRATEGY_CHOICES = ("file", *TACTICS)


class PolicyFault(RuntimeError):
    pass


@dataclass(frozen=True)
class PolicySpec:
    source: str = "hold"
    strategy: str = "file"
    # Older competition snapshots pinned a tactic before files could declare one.
    locked_strategy: bool = False

    def __post_init__(self):
        if self.strategy not in STRATEGY_CHOICES:
            raise ValueError(f"strategy must be one of {', '.join(STRATEGY_CHOICES)}")


class HoldPolicy:
    width = 61
    scale = 1.0
    home = HOME
    identity: ClassVar[dict] = {
        "name": "Hold stance",
        "source": "builtin:hold",
        "contract": "locomotion_v1",
        "declared_tactic": None,
    }

    def act(self, obs):
        return np.zeros(14, dtype=np.float32)


def report_metadata(metadata):
    """Bound descriptive metadata in reports without changing loader inputs."""
    summary, used = {}, 0
    for key, value in sorted(metadata.items()):
        if len(key) > 128 or len(value) > 4096 or len(summary) >= 32:
            continue
        size = len(key.encode("utf-8")) + len(value.encode("utf-8"))
        if size > 4096 or used + size > 16 * 1024:
            continue
        summary[key] = value
        used += size
    return summary, len(metadata) - len(summary)


class OnnxPolicy:
    def __init__(self, path: Path, budget: float = 0.2):
        self.budget = budget
        options = ort.SessionOptions()
        options.intra_op_num_threads = 1
        options.inter_op_num_threads = 1
        options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        self.session = ort.InferenceSession(
            str(path),
            sess_options=options,
            providers=["CPUExecutionProvider"],
        )
        inputs, outputs = self.session.get_inputs(), self.session.get_outputs()
        if len(inputs) != 1 or len(outputs) != 1:
            raise ValueError("Only feed-forward ONNX with one input and one output is supported")
        inp, out = inputs[0], outputs[0]
        if inp.type != "tensor(float)" or out.type != "tensor(float)":
            raise ValueError("Policy input/output must be float32")
        if inp.shape not in ([1, 61], [1, 72]) or out.shape != [1, 14]:
            raise ValueError(f"Expected [1,61] or [1,72] -> [1,14], got {inp.shape} -> {out.shape}")
        self.width = inp.shape[1]
        meta = self.session.get_modelmeta().custom_metadata_map
        if self.width == 72 and meta.get("duckfight_contract") != "sumo_v1":
            raise ValueError("72-input policies must declare duckfight_contract=sumo_v1 metadata")
        # A sumo graph may inherit metadata from an embedded walker; its commands
        # always come from the graph itself. Only a bare walker uses this field.
        declared_tactic = meta.get("duckfight_tactic") if self.width == 61 else None
        if declared_tactic == "hold":
            declared_tactic = "idle"
        if declared_tactic is not None and declared_tactic not in TACTICS:
            raise ValueError(f"duckfight_tactic must be one of {', '.join(TACTICS)} (or hold)")
        if meta.get("joint_names") and tuple(meta["joint_names"].split(",")) != JOINT_NAMES:
            raise ValueError("Policy joint order disagrees with Microduck's 14-joint contract")
        names = meta.get("observation_names", "")
        if names and not names.startswith(
            "base_ang_vel,projected_gravity,joint_pos,joint_vel,actions,"
        ):
            raise ValueError(
                "Policy must use projected gravity and the documented observation order"
            )
        self.scale = float(meta.get("action_scale", 1))
        if not math.isfinite(self.scale) or not 0 < self.scale <= 5:
            raise ValueError("Invalid policy action_scale")
        self.home = HOME.copy()
        if "default_joint_pos" in meta:
            home = np.array([float(n) for n in meta["default_joint_pos"].split(",")])
            if home.shape != (14,) or not np.isfinite(home).all():
                raise ValueError("Invalid policy default_joint_pos")
            if not np.allclose(home, HOME, atol=0.002):
                raise ValueError(
                    "Policy uses a different home pose; re-export for the STAND2 model"
                )
            # Export metadata is rounded to 3 decimals. Use the exact shared HOME.
        self.input_name, self.output_name = inp.name, out.name
        metadata_summary, metadata_omitted = report_metadata(meta)
        self.identity = {
            "name": path.stem,
            "source": path.name,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "contract": "sumo_v1" if self.width == 72 else "locomotion_v1",
            "declared_tactic": declared_tactic,
            "action_scale": self.scale,
            "metadata": metadata_summary,
        }
        if metadata_omitted:
            self.identity["metadata_omitted"] = metadata_omitted

    def act(self, obs):
        options = ort.RunOptions()
        deadline = Timer(self.budget, lambda: setattr(options, "terminate", True))
        deadline.daemon = True
        deadline.start()
        try:
            result = self.session.run(
                [self.output_name],
                {self.input_name: obs[None].astype(np.float32)},
                options,
            )[0]
        except Exception as error:
            raise PolicyFault(f"ONNX inference failed: {error}") from error
        finally:
            deadline.cancel()
        return result[0]


def resolve_strategy(identity, requested="file"):
    """Resolve the policy's command source before a bout starts."""
    if "locked_tactic" in identity:
        return identity["locked_tactic"]
    if identity["contract"] == "sumo_v1":
        return "autonomous"
    if identity.get("declared_tactic"):
        return identity["declared_tactic"]
    if requested in TACTICS:
        return requested
    if requested != "file":
        raise ValueError("Unsupported tactic")
    if identity.get("source") == "builtin:hold":
        return "idle"
    raise ValueError(
        "This 61-input walker needs duckfight_tactic ONNX metadata for a team match. "
        f"Declare one of {', '.join(TACTICS)}, or export an autonomous 72-input sumo_v1 policy."
    )


def load_policy(spec: PolicySpec):
    policy = HoldPolicy() if spec.source == "hold" else OnnxPolicy(Path(spec.source))
    # Per-instance identity: a caller cannot mutate HoldPolicy's class-level descriptor.
    policy.identity = policy.identity.copy()
    if spec.locked_strategy and spec.strategy != "file":
        policy.identity["locked_tactic"] = spec.strategy
    policy.identity["strategy"] = resolve_strategy(policy.identity, spec.strategy)
    return policy


def commands(
    strategy: str, own, other, elapsed: float, fighting: bool, radius: float = 1.0
) -> np.ndarray:
    cmd = np.zeros(13, dtype=np.float32)
    if not fighting or strategy == "idle":
        return cmd
    dx, dy = other[0] - own[0], other[1] - own[1]
    heading = math.atan2(dy, dx)
    if strategy in ("pressure", "counter"):
        # A tactical controller commands a trained gait. No forces or poses are scripted.
        # Near the boundary, face back into the ring; physical pushes can still take us out.
        if math.hypot(own[0], own[1]) > radius - 0.12:
            heading = math.atan2(-own[1], -own[0])
        delta = math.atan2(math.sin(heading - own[2]), math.cos(heading - own[2]))
        cmd[0] = (0.55 if strategy == "pressure" else 0.25) * max(0, math.cos(delta))
        cmd[2] = np.clip(2 * delta, -0.8, 0.8)
        return cmd
    if strategy == "retreat":
        heading += math.pi
    delta = math.atan2(math.sin(heading - own[2]), math.cos(heading - own[2]))
    cmd[0] = 0.30 * max(0.0, math.cos(delta))
    cmd[2] = np.clip(2.0 * delta, -1.0, 1.0)
    return cmd
