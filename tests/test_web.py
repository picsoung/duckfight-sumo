import json
import time
from itertools import pairwise

import pytest
from fastapi.testclient import TestClient
from test_policy import make_policy

from duckfight.download import BUNDLED
from duckfight.web import create_app


@pytest.fixture
def client(robot_dir, tmp_path):
    policies = tmp_path / "policies"
    policies.mkdir()
    with TestClient(create_app(robot_dir, policies, tmp_path / "runs")) as client:
        yield client


def test_console_and_model_inventory(client):
    assert client.get("/").status_code == 200
    assert client.get("/api/policies").json() == [{"id": "hold", "name": "Hold stance · built-in"}]
    assert client.get("/static/console.js").status_code == 200
    assert client.get("/vendor/three/build/three.module.js").status_code == 200
    assert client.get("/static/venue.js").status_code == 200


def test_exhibition_is_unavailable_without_verified_baselines(client):
    presets = client.get("/api/presets").json()
    assert presets["exhibition"]["available"] is False
    assert presets["exhibition"]["request"]["mode"] == "single"
    assert set(presets["tactics"]) >= {"pressure", "counter"}


def test_team_corners_run_the_policy_files_without_tactic_fields(client, tmp_path):
    models = [
        ("autonomous", 72, {"duckfight_contract": "sumo_v1"}, "autonomous"),
        ("walker", 61, {"duckfight_tactic": "retreat"}, "retreat"),
    ]
    for name, width, metadata, strategy in models:
        path = make_policy(tmp_path / f"{name}.onnx", width=width, metadata=metadata)
        item = client.post(
            "/api/policies", params={"filename": path.name}, content=path.read_bytes()
        )
        assert item.status_code == 201 and item.json()["strategy"] == strategy
    response = client.post(
        "/api/matches",
        json={
            "a": "autonomous.onnx",
            "b": "walker.onnx",
            "mode": "single",
            "time_limit": 0.1,
            "realtime": False,
        },
    )
    assert response.status_code == 202
    identity = response.json()["id"]
    for _ in range(100):
        state = client.get(f"/api/matches/{identity}").json()
        if state["progress"]["status"] != "running":
            break
        time.sleep(0.1)
    assert state["progress"]["status"] == "draw", state
    assert [p["strategy"] for p in state["match"]["policies"]] == ["autonomous", "retreat"]


def test_undeclared_walker_does_not_inherit_exhibition_tactic_by_name(client, tmp_path):
    custom = make_policy(tmp_path / "fake.onnx")
    item = client.post(
        "/api/policies", params={"filename": "alpha_walking.onnx"}, content=custom.read_bytes()
    ).json()
    assert "duckfight_tactic" in item["match_error"]
    assert "duckfight_tactic" in client.get("/api/policies").json()[1]["match_error"]
    for override in ({}, {"a_strategy": "pressure"}):
        response = client.post("/api/matches", json={"a": item["id"], **override})
        assert response.status_code == 400
        assert "duckfight_tactic" in response.json()["detail"]
    reference = client.post(
        "/api/policies",
        params={"filename": "a-practice-walker.onnx"},
        content=(BUNDLED / "alpha_walking.onnx").read_bytes(),
    ).json()
    assert reference["practice"] and reference["strategy"] == "pressure"


@pytest.mark.parametrize(
    "payload",
    [
        {"a": "../../private.onnx"},
        {"a_strategy": "unknown"},
        {"time_limit": 0},
        {"radius": 0},
        {"seed": -1},
        {"max_rounds": 1},
        {"mode": "unsupported"},
        {"countdown_seconds": -1},
    ],
)
def test_invalid_match_requests_do_not_start_a_worker(client, payload):
    assert client.post("/api/matches", json=payload).status_code in (400, 422)


def test_local_api_runs_real_subprocess_and_serves_its_replay(client):
    response = client.post(
        "/api/matches", json={"time_limit": 0.1, "max_rounds": 3, "realtime": False}
    )
    assert response.status_code == 202
    identity = response.json()["id"]
    for _ in range(100):
        state = client.get(f"/api/matches/{identity}").json()
        if state["progress"]["status"] not in ("running", "queued"):
            break
        time.sleep(0.1)
    assert state["progress"]["status"] == "draw", state
    assert state["match"]["score"] == [0, 0]
    replay = client.get(f"/api/matches/{identity}/rounds/1").json()
    assert len(replay["time"]) == len(replay["poses"]) > 1
    assert client.get(f"/api/matches/{identity}/rounds/0").status_code == 404
    assert client.get(f"/api/matches/{identity}/scene").status_code == 200
    assert len(client.get("/api/matches").json()) == 1


def test_missing_match_is_404(client):
    assert client.get("/api/matches/does-not-exist").status_code == 404
    assert client.get("/api/matches/0000000000000000").status_code == 404


def test_restart_marks_interrupted_matches_failed(robot_dir, tmp_path):
    directory = tmp_path / "runs" / "0123456789abcdef"
    directory.mkdir(parents=True)
    (directory / "status.json").write_text(json.dumps({"status": "running"}))
    with TestClient(create_app(robot_dir, tmp_path / "policies", directory.parent)) as client:
        status = client.get("/api/matches/0123456789abcdef").json()["progress"]
        assert status["status"] == "failed"
        assert "interrupted" in status["error"]


def test_realtime_match_streams_frames_and_can_resume_at_the_final_state(client):
    response = client.post(
        "/api/matches", json={"time_limit": 0.2, "max_rounds": 3, "countdown_seconds": 0}
    )
    identity = response.json()["id"]
    with client.stream("GET", f"/api/matches/{identity}/events") as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        assert "content-encoding" not in response.headers
        events = [
            json.loads(line[6:]) for line in response.iter_lines() if line.startswith("data: ")
        ]
    frames = [e for e in events if e["kind"] == "frame"]
    assert frames
    assert all(len(frame["poses"]) == 31 for frame in frames)
    assert all(frame["entrants_by_side"] in ([0, 1], [1, 0]) for frame in frames)
    assert events[-1]["kind"] == "match_end"
    assert events[-1]["status"] == "draw"
    assert all(a["sequence"] < b["sequence"] for a, b in pairwise(events))
    final = client.get(f"/api/matches/{identity}/events").text
    assert '"kind":"match_end"' in final
    assert client.get(f"/api/matches/{identity}").json()["match"]["realtime"] is True


def test_single_bout_mode_runs_once_and_stops(client):
    response = client.post(
        "/api/matches",
        json={
            "mode": "single",
            "max_rounds": 1,
            "time_limit": 0.1,
            "realtime": False,
            "a_strategy": "pressure",
            "b_strategy": "counter",
        },
    )
    assert response.status_code == 202
    identity = response.json()["id"]
    for _ in range(100):
        result = client.get(f"/api/matches/{identity}").json()
        if result["progress"]["status"] != "running":
            break
        time.sleep(0.1)
    assert result["match"]["mode"] == "single"
    assert result["match"]["rules"]["wins_to_take_match"] == 1
    assert result["match"]["rules"]["max_rounds"] == 1
    assert len(result["match"]["rounds"]) == 1
    assert result["progress"]["status"] == "draw"
    assert "contact_seconds" in result["match"]["rounds"][0]["metrics"]
