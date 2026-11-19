import math
import os
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

JOINT_NAMES = (
    "left_hip_yaw",
    "left_hip_roll",
    "left_hip_pitch",
    "left_knee",
    "left_ankle",
    "neck_pitch",
    "head_pitch",
    "head_yaw",
    "head_roll",
    "right_hip_yaw",
    "right_hip_roll",
    "right_hip_pitch",
    "right_knee",
    "right_ankle",
)
# STAND2 / HOME_FRAME from microduck_rl, in the exported policy's joint order.
HOME = np.array(
    [
        0,
        -0.0872664626,
        -0.457924,
        -0.004940,
        0.452984,
        0.3490658504,
        0.3490658504,
        0,
        0,
        0,
        0.0872664626,
        0.457924,
        0.004940,
        -0.452984,
    ],
    dtype=np.float64,
)
DT = 0.005
DECIMATION = 4
CONTROL_DT = DT * DECIMATION


@dataclass(frozen=True)
class Rules:
    radius: float = 1.0
    time_limit: float = 45.0
    ringout_grace: float = 0.1
    spawn_fraction: float = 0.5
    settle: float = 0.0
    wins_to_take_match: int = 2
    max_rounds: int = 5

    def __post_init__(self):
        for name in ("radius", "time_limit", "ringout_grace", "spawn_fraction", "settle"):
            if not math.isfinite(getattr(self, name)):
                raise ValueError(f"{name} must be finite")
        if not 0.4 <= self.radius <= 3:
            raise ValueError("radius must be between 0.4 and 3 metres")
        if not DT <= self.time_limit <= 180:
            raise ValueError("time_limit must be between 0.005 and 180 seconds")
        if not 0 <= self.ringout_grace <= 1 or not 0 <= self.settle <= 5:
            raise ValueError("invalid ring-out grace or settle time")
        if not 0.25 <= self.spawn_fraction <= 0.7:
            raise ValueError("spawn_fraction must be between 0.25 and 0.7")
        if not 1 <= self.wins_to_take_match <= 5:
            raise ValueError("wins_to_take_match must be between 1 and 5")
        if not 2 * self.wins_to_take_match - 1 <= self.max_rounds <= 15:
            raise ValueError("max_rounds must allow a decisive match and be at most 15")

    def to_dict(self):
        return asdict(self)


def robot_directory(path: str | Path | None = None) -> Path:
    """Find assets without importing mjlab, torch, or any training task registry."""
    if path is not None:
        candidate = Path(path).expanduser().resolve()
    elif os.environ.get("MICRODUCK_RL_DIR"):
        candidate = Path(os.environ["MICRODUCK_RL_DIR"]).expanduser().resolve()
    elif (Path(__file__).parent / "assets/robot/robot_allcollisions.xml").is_file():
        candidate = Path(__file__).parent / "assets/robot"
    else:
        # Source checkout: duckfight-club/simulator/src/duckfight/config.py.
        candidate = Path(__file__).resolve().parents[4] / "microduck_rl"
    if (candidate / "src/mjlab_microduck/robot/microduck").is_dir():
        candidate = candidate / "src/mjlab_microduck/robot/microduck"
    if not (candidate / "robot_allcollisions.xml").is_file():
        raise ValueError(
            "Microduck model missing. Pass --robot-dir /path/to/microduck_rl "
            "or set MICRODUCK_RL_DIR."
        )
    return candidate
