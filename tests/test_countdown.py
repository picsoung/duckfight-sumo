import json

from duckfight.config import Rules
from duckfight.match import play_match
from duckfight.policy import HoldPolicy, PolicySpec


def test_countdown_holds_the_start_pose_and_policies_until_the_bell(
    robot_dir, tmp_path, monkeypatch
):
    class Clock:
        value = 0.0

        def sleep(self, seconds):
            self.value += seconds

        def monotonic(self):
            return self.value

    clock = Clock()
    monkeypatch.setattr("duckfight.match.time.sleep", clock.sleep)
    monkeypatch.setattr("duckfight.engine.time.monotonic", clock.monotonic)
    from duckfight import match

    events, actions = [], []
    original_write, original_act = match.write_json, HoldPolicy.act

    def capture(path, content):
        if path.name == "live.json":
            events.append((clock.value, json.loads(json.dumps(content))))
        original_write(path, content)

    def act(self, observation):
        actions.append(clock.value)
        return original_act(self, observation)

    monkeypatch.setattr(match, "write_json", capture)
    monkeypatch.setattr(HoldPolicy, "act", act)
    result = play_match(
        robot_dir,
        (PolicySpec(), PolicySpec()),
        Rules(time_limit=0.04, max_rounds=1, wins_to_take_match=1),
        1,
        tmp_path / "countdown",
        realtime=True,
        countdown_seconds=3,
    )
    countdown = [(wall, state) for wall, state in events if state["kind"] == "countdown"]
    assert [state["countdown"] for _, state in countdown] == [3, 2, 1]
    assert [wall for wall, _ in countdown] == [0, 1, 2]
    assert all(state["elapsed"] == 0 for _, state in countdown)
    assert countdown[0][1]["poses"] == countdown[-1][1]["poses"]
    assert actions and min(actions) >= 3
    first_frame = next((wall, state) for wall, state in events if state["kind"] == "frame")
    assert first_frame[0] == 3
    assert first_frame[1]["elapsed"] == 0
    assert result["rounds"][0]["elapsed"] == 0.04
    assert len(result["rounds"]) == 1


def test_fast_single_bout_still_stops_after_one_draw(robot_dir, tmp_path):
    result = play_match(
        robot_dir,
        (PolicySpec(), PolicySpec()),
        Rules(time_limit=0.02, max_rounds=1, wins_to_take_match=1),
        1,
        tmp_path / "single",
    )
    assert result["mode"] == "single"
    assert result["status"] == "draw"
    assert result["winner"] is None
    assert len(result["rounds"]) == 1
