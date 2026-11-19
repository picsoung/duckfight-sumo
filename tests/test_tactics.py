import numpy as np
import pytest

from duckfight.config import Rules
from duckfight.engine import Duel
from duckfight.policy import HoldPolicy, PolicySpec, commands


def test_tactics_change_commands_without_changing_joint_actions():
    own, opponent = (-0.25, 0, 0), (0.25, 0, np.pi)
    pressure = commands("pressure", own, opponent, 0, True, 0.5)
    counter = commands("counter", own, opponent, 0, True, 0.5)
    assert pressure[0] == pytest.approx(0.55)
    assert counter[0] == pytest.approx(0.25)
    np.testing.assert_array_equal(pressure[3:], np.zeros(10))
    np.testing.assert_array_equal(commands("pressure", own, opponent, 0, False), np.zeros(13))


def test_boundary_guard_stops_commanding_outward_and_turns_inward():
    command = commands("pressure", (0.48, 0, 0), (0.6, 0, 0), 0, True, 0.5)
    assert command[0] == 0
    assert abs(command[2]) == pytest.approx(0.8)
    inward = commands("pressure", (0.48, 0, np.pi), (0.6, 0, 0), 0, True, 0.5)
    assert inward[0] > 0
    assert abs(inward[2]) < 1e-6


def test_unsupported_tactic_is_rejected():
    with pytest.raises(ValueError):
        PolicySpec(strategy="teleport")


def test_floor_contact_does_not_count_as_fighter_contact(arena):
    game = Duel(arena, [HoldPolicy(), HoldPolicy()], ["idle", "idle"], Rules(time_limit=0.1), 1)
    result = game.run()
    assert result.metrics["contact_seconds"] == 0
    assert result.metrics["first_contact_s"] is None
    assert result.metrics["physics_steps"] == 20


def test_fighter_contact_is_measured_from_physics(arena):
    game = Duel(arena, [HoldPolicy(), HoldPolicy()], ["idle", "idle"], Rules(time_limit=0.1), 1)
    game.data.qpos[arena.robots[0].free] = -0.03
    game.data.qpos[arena.robots[1].free] = 0.03
    import mujoco

    mujoco.mj_forward(game.model, game.data)
    game.step(0)
    assert 0 < game.metrics["contact_seconds"] <= 0.02
    assert game.metrics["first_contact_s"] == 0.005
