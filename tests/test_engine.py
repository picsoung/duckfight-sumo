import mujoco
import numpy as np

from duckfight.config import Rules
from duckfight.engine import Duel
from duckfight.policy import HoldPolicy


def duel(arena, policies=None, **kwargs):
    return Duel(
        arena,
        policies or [HoldPolicy(), HoldPolicy()],
        ["idle", "idle"],
        Rules(time_limit=0.1, settle=0, **kwargs),
        42,
    )


def test_two_robots_have_independent_actuators_and_both_collide(arena):
    a, b = arena.robots
    assert arena.model.nu == 28
    assert set(a.actuators).isdisjoint(b.actuators)
    assert set(a.qpos).isdisjoint(b.qpos)
    game = duel(arena)
    game.data.qpos[a.free] = -0.03
    game.data.qpos[b.free] = 0.03
    mujoco.mj_forward(game.model, game.data)
    assert any(
        game.model.body(int(game.model.geom_bodyid[c.geom1])).name.startswith("duck0/")
        and game.model.body(int(game.model.geom_bodyid[c.geom2])).name.startswith("duck1/")
        or game.model.body(int(game.model.geom_bodyid[c.geom1])).name.startswith("duck1/")
        and game.model.body(int(game.model.geom_bodyid[c.geom2])).name.startswith("duck0/")
        for c in game.data.contact
    )


def test_policy_sees_only_own_proprioception_and_history(arena):
    game = duel(arena)
    a, _b = arena.robots
    game.data.qpos[a.qpos[0]] += 0.05
    game.last_actions[0] = 0.25
    mujoco.mj_forward(game.model, game.data)
    obs_a, obs_b = [game.observation(i, 0, True) for i in (0, 1)]
    assert obs_a.shape == obs_b.shape == (61,)
    np.testing.assert_allclose(obs_a[6], 0.05, atol=1e-6)
    np.testing.assert_allclose(obs_b[6], 0, atol=1e-6)
    assert (obs_a[34:48] == 0.25).all()
    assert (obs_b[34:48] == 0).all()


def test_repeat_run_same_platform_reproduces_after_reset(arena):
    a, b = duel(arena).run(), duel(arena).run()
    assert a.verdict == b.verdict
    np.testing.assert_array_equal(a.qpos, b.qpos)
    np.testing.assert_array_equal(a.actions, b.actions)


class BadPolicy(HoldPolicy):
    def act(self, obs):
        return np.full(14, np.nan)


def test_nan_policy_loses_without_poisoning_opponent_or_physics(arena):
    game = duel(arena, [BadPolicy(), HoldPolicy()])
    before = game.data.qpos.copy()
    verdict, elapsed, _detail = game.step(0)
    assert verdict.winner == 1
    assert verdict.reason == "policy_fault"
    assert elapsed == 0
    np.testing.assert_array_equal(game.data.qpos, before)


def test_both_bad_policies_win_nothing(arena):
    verdict = duel(arena, [BadPolicy(), BadPolicy()]).run().verdict
    assert verdict.winner is None
    assert verdict.reason == "policy_fault"


def test_fall_inside_ring_stays_in_play(arena):
    game = duel(arena)
    robot = arena.robots[0]
    game.data.qpos[robot.free + 2] = 0.08
    game.data.qpos[robot.free + 3 : robot.free + 7] = [0.70710678, 0, 0.70710678, 0]
    mujoco.mj_forward(game.model, game.data)
    assert game.run().verdict.reason == "timeout"


def test_new_contract_is_egocentric_and_has_boundary_and_opponent(arena):
    class Sumo(HoldPolicy):
        width = 72

    game = duel(arena, [Sumo(), Sumo()])
    a, b = [game.observation(i, 0, True) for i in (0, 1)]
    assert a.shape == b.shape == (72,)
    np.testing.assert_allclose(a[61:63], [1, 0], atol=1e-6)
    np.testing.assert_allclose(b[61:63], [1, 0], atol=1e-6)
    np.testing.assert_allclose(a[69:72], [0.5, 1, 1], atol=1e-6)
    assert not np.any(a[48:61])


def test_ringout_decision_stops_on_physics_substep(arena):
    game = duel(arena, ringout_grace=0.015)
    game.data.qpos[arena.robots[0].free] = -1.2
    mujoco.mj_forward(game.model, game.data)
    result = game.run()
    assert result.verdict.reason == "ringout"
    assert result.verdict.winner == 1
    assert result.elapsed == 0.015
