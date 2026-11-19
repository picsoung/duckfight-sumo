import pytest

from duckfight.config import Rules
from duckfight.evaluation import evaluate
from duckfight.policy import PolicySpec


def test_evaluation_repeats_each_seed_on_both_sides(robot_dir):
    report = evaluate(
        robot_dir,
        (PolicySpec("hold", "pressure"), PolicySpec("hold", "counter")),
        Rules(time_limit=0.04),
        [1, 2],
    )
    assert len(report["bouts"]) == 4
    assert [(b["seed"], b["entrants_by_side"]) for b in report["bouts"]] == [
        (1, [0, 1]),
        (1, [1, 0]),
        (2, [0, 1]),
        (2, [1, 0]),
    ]
    assert report["draws"] == 4
    assert report["voids"] == 0
    assert report["wins"] == [0, 0]
    assert report["contact_bouts"] == 0
    assert len(report["implementation_sha256"]) == 64
    assert [p["strategy"] for p in report["policies"]] == ["pressure", "counter"]


@pytest.mark.parametrize("seeds", [[], [1, 1], [-1], [2**32]])
def test_evaluation_rejects_bad_seed_sets(robot_dir, seeds):
    with pytest.raises(ValueError):
        evaluate(robot_dir, (PolicySpec(), PolicySpec()), Rules(), seeds)
