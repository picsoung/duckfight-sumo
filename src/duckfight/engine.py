"""A synchronous two-policy world. Every policy sees the same pre-step state."""

import math
import time
from collections.abc import Callable
from dataclasses import dataclass, field

import mujoco
import numpy as np

from .config import CONTROL_DT, DECIMATION, DT, Rules
from .policy import PolicyFault, commands, resolve_strategy
from .referee import Referee, Verdict
from .scene import Arena
from .vendor.actuator import Servos


@dataclass
class Round:
    verdict: Verdict
    elapsed: float
    time: np.ndarray
    qpos: np.ndarray
    poses: np.ndarray
    actions: np.ndarray
    detail: str | None = None
    metrics: dict = field(default_factory=dict)


class Duel:
    def __init__(self, arena: Arena, policies, strategies, rules: Rules, seed: int):
        self.arena, self.rules = arena, rules
        self.model = arena.model
        self.data = mujoco.MjData(self.model)
        self.data.qpos[:] = arena.initial_qpos
        self.policies = policies
        self.strategies = [
            resolve_strategy(p.identity, strategy)
            for p, strategy in zip(policies, strategies, strict=True)
        ]
        self.last_actions = np.zeros((2, 14), dtype=np.float32)
        streams = np.random.SeedSequence(seed).spawn(2)
        self.servos = [
            Servos(self.model, r.dof, r.actuators, np.random.default_rng(streams[i]))
            for i, r in enumerate(arena.robots)
        ]
        mujoco.mj_forward(self.model, self.data)
        for servo in self.servos:
            servo.drive(self.data, np.zeros(14))
        mujoco.mj_forward(self.model, self.data)
        self.prev_vel = [self.data.qvel[r.dof].copy() for r in arena.robots]
        self.referee = Referee(rules)
        self.metrics = {"contact_seconds": 0.0, "first_contact_s": None, "physics_steps": 0}
        self.contact_ticks = 0
        self.geom_side = np.array(
            [
                0
                if self.model.body(int(body)).name.startswith("duck0/")
                else 1
                if self.model.body(int(body)).name.startswith("duck1/")
                else -1
                for body in self.model.geom_bodyid
            ]
        )

    def location(self, side):
        r = self.arena.robots[side]
        rotation = self.data.xmat[r.trunk].reshape(3, 3)
        return (*self.data.qpos[r.free : r.free + 2], math.atan2(rotation[1, 0], rotation[0, 0]))

    def observation(self, side: int, elapsed: float, fighting: bool) -> np.ndarray:
        r, opponent = self.arena.robots[side], self.arena.robots[1 - side]
        policy = self.policies[side]
        own, other = self.location(side), self.location(1 - side)
        obs = np.empty(policy.width, dtype=np.float32)
        gyro = self.model.sensor(r.prefix + "imu_ang_vel").adr[0]
        rotation = self.data.xmat[r.trunk].reshape(3, 3)
        obs[0:3] = self.data.sensordata[gyro : gyro + 3]
        obs[3:6] = rotation.T @ np.array([0, 0, -1])
        obs[6:20] = self.data.qpos[r.qpos] - policy.home
        obs[20:34] = self.prev_vel[side]
        obs[34:48] = self.last_actions[side]
        obs[48:61] = (
            0
            if policy.width == 72
            else commands(self.strategies[side], own, other, elapsed, fighting, self.rules.radius)
        )
        if policy.width == 72:
            c, s = math.cos(own[2]), math.sin(own[2])
            yaw_inv = np.array([[c, s], [-s, c]])
            xy = self.data.qpos[r.free : r.free + 2]
            other_xy = self.data.qpos[opponent.free : opponent.free + 2]
            # MuJoCo freejoint translational qvel is expressed in world coordinates.
            v = self.data.qvel[
                int(self.model.jnt_dofadr[self.model.joint(r.prefix + "trunk_base_freejoint").id]) :
            ][:2]
            ov = self.data.qvel[
                int(
                    self.model.jnt_dofadr[
                        self.model.joint(opponent.prefix + "trunk_base_freejoint").id
                    ]
                ) :
            ][:2]
            heading = other[2] - own[2]
            obs[61:63] = yaw_inv @ (other_xy - xy)
            obs[63:65] = yaw_inv @ (ov - v)
            obs[65:67] = [math.sin(heading), math.cos(heading)]
            obs[67:69] = yaw_inv @ -xy
            obs[69] = self.rules.radius - np.linalg.norm(xy)
            obs[70] = max(0, 1 - elapsed / self.rules.time_limit)
            obs[71] = self.data.xmat[opponent.trunk].reshape(3, 3)[2, 2]
        return obs

    def pose(self):
        return np.column_stack((self.data.xpos, self.data.xquat)).astype(np.float32)

    def step(self, elapsed: float, fighting: bool = True):
        observations = [self.observation(i, elapsed, fighting) for i in (0, 1)]
        faults, detail, actions = [], [], []
        for i in (0, 1):
            try:
                if not np.isfinite(observations[i]).all():
                    return Verdict(None, "simulation_fault"), elapsed, "Non-finite observation"
                # Only the trusted neutral stance runs before the bell. Entrants cannot
                # move an opponent out during untimed settling or retain hidden state.
                action = (
                    np.asarray(self.policies[i].act(observations[i]), dtype=np.float32)
                    if fighting
                    else np.zeros(14, dtype=np.float32)
                )
                if action.shape != (14,) or not np.isfinite(action).all():
                    raise PolicyFault("Expected 14 finite actions")
                actions.append(action)
                faults.append(False)
            except Exception as error:  # noqa: BLE001 - an entrant failure must become a verdict
                faults.append(True)
                detail.append(f"side {i}: {type(error).__name__}: {error}")
                actions.append(np.zeros(14, dtype=np.float32))
        if any(faults):
            return (
                Verdict(
                    1 - faults.index(True) if faults.count(True) == 1 else None, "policy_fault"
                ),
                elapsed,
                "; ".join(detail),
            )
        self.prev_vel = [self.data.qvel[r.dof].copy() for r in self.arena.robots]
        self.last_actions[:] = actions
        targets = [p.home + a * p.scale for p, a in zip(self.policies, actions)]
        for substep in range(DECIMATION):
            for servo, target in zip(self.servos, targets):
                servo.drive(self.data, target)
            old_time = self.data.time
            warning_counts = self.data.warning.number.copy()
            mujoco.mj_step(self.model, self.data)
            # A solver reset is a void round, never a ring-out from the reset pose.
            numerical = [
                mujoco.mjtWarning.mjWARN_BADQPOS,
                mujoco.mjtWarning.mjWARN_BADQVEL,
                mujoco.mjtWarning.mjWARN_BADQACC,
                mujoco.mjtWarning.mjWARN_BADCTRL,
            ]
            if (
                self.data.time < old_time
                or any(self.data.warning[w].number > warning_counts[w] for w in numerical)
                or not np.isfinite(self.data.qpos).all()
                or not np.isfinite(self.data.qvel).all()
            ):
                return Verdict(None, "simulation_fault"), elapsed, "MuJoCo numerical fault/reset"
            now = elapsed + (substep + 1) * DT
            if fighting:
                self.metrics["physics_steps"] += 1
                contact = self.data.contact
                a, b = self.geom_side[contact.geom1], self.geom_side[contact.geom2]
                if np.any((a >= 0) & (b >= 0) & (a != b)):
                    self.contact_ticks += 1
                    self.metrics["contact_seconds"] = self.contact_ticks * DT
                    if self.metrics["first_contact_s"] is None:
                        self.metrics["first_contact_s"] = now
                xy = [self.data.qpos[r.free : r.free + 2] for r in self.arena.robots]
                verdict = self.referee.check(xy, now)
                if verdict:
                    mujoco.mj_forward(self.model, self.data)
                    return verdict, now, None
        # Match mjlab's extra actuator write after the four substeps.
        for servo, target in zip(self.servos, targets):
            servo.drive(self.data, target)
        mujoco.mj_forward(self.model, self.data)
        return None, elapsed + CONTROL_DT, None

    def run(
        self,
        *,
        realtime: bool = False,
        on_frame: Callable[[float, np.ndarray, float], None] | None = None,
    ) -> Round:
        for k in range(round(self.rules.settle / CONTROL_DT)):
            verdict, _, detail = self.step(0, fighting=False)
            if verdict:
                return Round(
                    verdict,
                    0,
                    np.array([0.0]),
                    self.data.qpos[None].copy(),
                    self.pose()[None],
                    np.empty((0, 2, 14)),
                    detail,
                )
        self.data.time = 0
        times, positions, poses, actions = [0.0], [self.data.qpos.copy()], [self.pose()], []
        elapsed, verdict, detail = 0, None, None
        started = time.monotonic()

        def emit(elapsed, pose):
            if realtime:
                # Pacing is outside physics: no steps/actions are skipped to meet a deadline.
                remaining = started + elapsed - time.monotonic()
                if remaining > 0:
                    time.sleep(remaining)
            if on_frame is not None:
                wall = time.monotonic() - started
                on_frame(elapsed, pose, elapsed / wall if wall > 0 and elapsed > 0 else 1.0)

        emit(0.0, poses[0])
        while verdict is None:
            verdict, elapsed, detail = self.step(elapsed)
            if verdict is not None and verdict.reason == "simulation_fault":
                # A reset/NaN pose is not a replay frame. Preserve the last valid state.
                break
            times.append(elapsed)
            positions.append(self.data.qpos.copy())
            poses.append(self.pose())
            actions.append(self.last_actions.copy())
            emit(elapsed, poses[-1])
        return Round(
            verdict,
            elapsed,
            np.array(times),
            np.array(positions),
            np.array(poses),
            np.asarray(actions).reshape(-1, 2, 14),
            detail,
            self.metrics.copy(),
        )
