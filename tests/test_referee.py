import pytest

from duckfight.config import DT, Rules
from duckfight.referee import Referee


def test_ringout_needs_continuous_grace_and_recrossing_resets_it():
    referee = Referee(Rules(ringout_grace=0.02))
    outside = [[1.01, 0], [0, 0]]
    assert referee.check(outside, DT) is None
    assert referee.check(outside, 2 * DT) is None
    assert referee.check([[0.99, 0], [0, 0]], 3 * DT) is None
    for tick in range(3):
        assert referee.check(outside, (4 + tick) * DT) is None
    verdict = referee.check(outside, 7 * DT)
    assert verdict.winner == 1
    assert verdict.reason == "ringout"


def test_boundary_is_in_and_both_exits_are_a_draw():
    referee = Referee(Rules(ringout_grace=0))
    assert referee.check([[1, 0], [-1, 0]], 0.1) is None
    verdict = referee.check([[1.001, 0], [-1.001, 0]], 0.105)
    assert verdict.winner is None
    assert verdict.reason == "double_ringout"


def test_ringout_on_timeout_tick_takes_priority():
    referee = Referee(Rules(time_limit=1, ringout_grace=0))
    verdict = referee.check([[0, 0], [0, 1.01]], 1)
    assert verdict.winner == 0
    assert verdict.reason == "ringout"


def test_timeout_is_a_draw_and_not_a_ranking_based_win():
    verdict = Referee(Rules(time_limit=1)).check([[0, 0], [0.8, 0]], 1)
    assert verdict.winner is None
    assert verdict.reason == "timeout"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"radius": float("nan")},
        {"time_limit": float("inf")},
        {"radius": 0},
        {"ringout_grace": -1},
        {"max_rounds": 2},
        {"spawn_fraction": 1},
    ],
)
def test_invalid_rules_fail_early(kwargs):
    with pytest.raises(ValueError):
        Rules(**kwargs)
