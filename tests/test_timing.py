import numpy as np

from duckfight.config import Rules
from duckfight.engine import Duel
from duckfight.policy import HoldPolicy
from duckfight.referee import Verdict


def test_entrant_cannot_act_during_untimed_settle(arena):
    class NeverBeforeBell(HoldPolicy):
        def act(self, obs):
            raise AssertionError("entrant called")

    game = Duel(
        arena, [NeverBeforeBell(), NeverBeforeBell()], ["idle", "idle"], Rules(time_limit=0.1), 1
    )
    verdict, _, _ = game.step(0, fighting=False)
    assert verdict is None


def test_invalid_physics_pose_is_not_written_as_a_replay_frame(arena, monkeypatch):
    game = Duel(arena, [HoldPolicy(), HoldPolicy()], ["idle", "idle"], Rules(time_limit=0.1), 1)

    def invalid_step(elapsed, fighting=True):
        game.data.qpos[:] = np.nan
        return Verdict(None, "simulation_fault"), elapsed, "test fault"

    monkeypatch.setattr(game, "step", invalid_step)
    replay = game.run()
    assert replay.verdict.reason == "simulation_fault"
    assert len(replay.time) == 1
    assert np.isfinite(replay.qpos).all()
    assert np.isfinite(replay.poses).all()


def test_realtime_pacing_preserves_physics_and_publishes_during_the_round(arena, monkeypatch):
    class Clock:
        value = 10.0

        def monotonic(self):
            return self.value

        def sleep(self, seconds):
            assert seconds > 0
            self.value += seconds

    clock = Clock()
    monkeypatch.setattr("duckfight.engine.time.monotonic", clock.monotonic)
    monkeypatch.setattr("duckfight.engine.time.sleep", clock.sleep)
    rules = Rules(time_limit=0.1)
    frames = []
    game = Duel(arena, [HoldPolicy(), HoldPolicy()], ["idle", "idle"], rules, 42)
    live = game.run(
        realtime=True,
        on_frame=lambda t, pose, rate: frames.append((t, clock.value, pose.copy(), rate)),
    )
    batch = Duel(arena, [HoldPolicy(), HoldPolicy()], ["idle", "idle"], rules, 42).run()
    np.testing.assert_array_equal(live.qpos, batch.qpos)
    np.testing.assert_array_equal(live.actions, batch.actions)
    assert len(frames) == len(live.time) > 2
    assert frames[0][0] == 0
    for elapsed, wall, pose, rate in frames:
        assert abs(wall - 10 - elapsed) < 1e-8
        assert abs(rate - 1) < 1e-8
    assert frames[1][0] < live.elapsed


def test_slow_simulation_reports_its_actual_speed_without_skipping_steps(arena, monkeypatch):
    class Clock:
        value = 0.0

        def monotonic(self):
            return self.value

        def sleep(self, seconds):
            self.value += seconds

    clock = Clock()
    monkeypatch.setattr("duckfight.engine.time.monotonic", clock.monotonic)
    monkeypatch.setattr("duckfight.engine.time.sleep", clock.sleep)
    game = Duel(arena, [HoldPolicy(), HoldPolicy()], ["idle", "idle"], Rules(time_limit=0.1), 42)
    original_step = game.step

    def slow_step(elapsed, fighting=True):
        clock.value += 0.04
        return original_step(elapsed, fighting)

    monkeypatch.setattr(game, "step", slow_step)
    rates = []
    result = game.run(realtime=True, on_frame=lambda t, pose, rate: rates.append(rate))
    assert len(result.time) == 6
    np.testing.assert_allclose(rates[1:], 0.5)
