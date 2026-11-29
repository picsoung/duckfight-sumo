import json
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from duckfight.config import Rules
from duckfight.portal_offline import Kit, create_app, digest, encode, write_json
from duckfight.portal_task import platform_id

BASELINE = Path(__file__).parents[1] / "src/duckfight/assets/baselines/alpha_walking.onnx"


def kit_fixture(tmp_path):
    sid, division, game = [str(uuid.uuid4()) for _ in range(3)]
    rules = Rules(radius=0.5, time_limit=0.02, max_rounds=1, wins_to_take_match=1).to_dict()
    rules.update(
        runner_platform=platform_id(),
        engine_version="sumo-1",
        tiebreak="Test-only explicit organizer decision.",
    )
    entries = []
    for name in ("A", "B"):
        policy, entry = str(uuid.uuid4()), str(uuid.uuid4())
        write_json(tmp_path / "placeholder.json", {})
        path = tmp_path / "policies" / f"{policy}.onnx"
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(BASELINE.read_bytes())
        entries.append(
            {
                "id": entry,
                "locked": {
                    "policy_id": policy,
                    "sha256": digest(path.read_bytes()),
                    "tactic": "chase",
                    "name": f"Demo {name}",
                },
            }
        )
    manifest = {
        "schema_version": 1,
        "session_id": sid,
        "entries": entries,
        "division": {"id": division, "rules": rules, "rules_hash": "0" * 64, "theme": {}},
        "games": [
            {
                "id": game,
                "round": 1,
                "slot": 0,
                "a_entry": entries[0]["id"],
                "b_entry": entries[1]["id"],
                "status": "ready",
                "offline_seed": 101,
            }
        ],
    }
    text = encode(manifest).decode()
    write_json(
        tmp_path / "access.json",
        {
            "session_id": sid,
            "token": "a" * 64,
            "manifest_text": text,
            "manifest_hash": digest(text.encode()),
            "portal": "http://localhost:5173",
        },
    )
    write_json(tmp_path / "download-complete.json", {"manifest_hash": digest(text.encode())})
    (tmp_path / "web/arena-demo").mkdir(parents=True)
    return Kit(tmp_path), game, entries


def test_offline_real_physics_keeps_draw_pending_until_explicit_resolution(tmp_path):
    kit, game, entries = kit_fixture(tmp_path)
    pending = kit.run(game, "unused", trusted=True)
    assert pending["result"]["winner"] is None
    with pytest.raises(ValueError, match="draw needs"):
        kit.accept()
    assert kit.games()[game]["status"] == "ready"
    record = kit.accept(
        entries[0]["id"], "Rehearsal only: exercised the recorded draw-resolution path."
    )
    assert kit.games()[game]["winner_entry"] == entries[0]["id"]
    assert record["result"]["simulator_status"] == "draw"
    assert len(record["artifacts"]) >= 3
    assert kit.access["token"] not in kit.journal()[0][1]["payload"]
    with TestClient(create_app(tmp_path)) as client:
        public = client.get(f"/api/club/public/game/{game}").json()
        assert public["names"] == ["Demo A", "Demo B"]
        assert public["status"] == "complete"
        assert client.get(f"/api/club/public/game/{game}/artifact/scene.json/0").status_code == 200
        assert client.get("/access.json").status_code == 404
        assert client.get(f"/policies/{entries[0]['locked']['policy_id']}.onnx").status_code == 404


def test_changed_weights_are_refused_and_operator_can_record_a_void(tmp_path):
    kit, game, entries = kit_fixture(tmp_path)
    path = tmp_path / "policies" / f"{entries[0]['locked']['policy_id']}.onnx"
    path.write_bytes(b"modified after export")
    with pytest.raises(ValueError, match="changed after field lock"):
        kit.run(game, "unused", trusted=True)
    record = kit.void("The local model was modified; no valid game was played.")
    assert record["decision"]["type"] == "void"
    assert kit.games()[game]["status"] == "void"
    assert kit.spec(kit.games()[game], 1)["seed"] != kit.spec(kit.games()[game], 2)["seed"]


def test_forfeit_is_distinct_from_physics_and_journal_tampering_is_rejected(tmp_path):
    kit, game, entries = kit_fixture(tmp_path)
    with pytest.raises(ValueError, match="participant"):
        kit.forfeit(game, "another-team", "Team withdrew before the event.")
    assert not kit.pending.exists()
    kit.forfeit(game, entries[0]["id"], "Team withdrew before the event.")
    assert kit.games()[game]["result"]["method"] == "forfeit"
    assert kit.games()[game]["winner_entry"] == entries[1]["id"]
    path = tmp_path / "records/000001/record.json"
    envelope = json.loads(path.read_text())
    envelope["payload"] += " "
    write_json(path, envelope)
    with pytest.raises(ValueError, match="signature"):
        kit.games()
