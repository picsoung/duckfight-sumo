import hashlib
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import onnx
import pytest

from duckfight.config import Rules
from duckfight.portal_task import platform_id, reject_external_weights, run
from duckfight.portal_worker import (
    PortalClient,
    prepare_sandbox_permissions,
    sandbox_command,
)

ASSETS = Path(__file__).parents[1] / "src/duckfight/assets/baselines"


def test_external_weights_are_rejected_before_runtime_resolution(tmp_path):
    model = onnx.load(ASSETS / "alpha_walking.onnx")
    tensor = model.graph.initializer[0]
    tensor.ClearField("raw_data")
    tensor.data_location = onnx.TensorProto.EXTERNAL
    tensor.external_data.add(key="location", value="/private/model-weights")
    path = tmp_path / "external.onnx"
    path.write_bytes(model.SerializeToString())
    with pytest.raises(ValueError, match="self-contained"):
        reject_external_weights(path)


def test_validation_uses_real_inference_and_physics_without_network(tmp_path):
    model = onnx.load(ASSETS / "alpha_walking.onnx")
    model.metadata_props.add(key="duckfight_tactic", value="retreat")
    onnx.save(model, tmp_path / "a.onnx")
    result = run({"kind": "validation"}, tmp_path, tmp_path / "output")
    assert result["valid"] and result["contract"] == "locomotion_v1"
    assert result["declared_tactic"] == "retreat"
    assert len(result["smoke_test"]["bouts"]) == 2
    assert result["runner_platform"] == platform_id()


def test_large_onnx_metadata_does_not_overflow_validation_or_smoke_reports(tmp_path):
    model = onnx.load(ASSETS / "alpha_walking.onnx")
    model.metadata_props.add(key="duckfight_tactic", value="chase")
    padding = model.metadata_props.add()
    padding.key, padding.value = "unrelated_training_notes", "A" * (3 * 1024 * 1024)
    path = tmp_path / "a.onnx"
    onnx.save(model, path)
    result = run({"kind": "validation"}, tmp_path, tmp_path / "output")
    assert result["valid"] and result["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert result["metadata_omitted"] == 1
    assert "unrelated_training_notes" not in result["metadata"]
    assert len(json.dumps(result).encode()) < 128 * 1024
    assert len(result["smoke_test"]["bouts"]) == 2


def test_validation_rejects_a_walker_without_team_behavior(tmp_path):
    (tmp_path / "a.onnx").write_bytes((ASSETS / "alpha_walking.onnx").read_bytes())
    result = run({"kind": "validation"}, tmp_path, tmp_path / "output")
    assert not result["valid"] and "duckfight_tactic" in result["error"]


@pytest.mark.parametrize("tactic", ["chase", "hold", "file"])
def test_task_writes_a_replay_and_preserves_a_draw(tmp_path, tactic):
    inputs, output = tmp_path / "inputs", tmp_path / "output"
    inputs.mkdir()
    output.mkdir()
    for side, declared in (("a", "counter"), ("b", "retreat")):
        model = onnx.load(ASSETS / "alpha_walking.onnx")
        model.metadata_props.add(key="duckfight_tactic", value=declared)
        onnx.save(model, inputs / f"{side}.onnx")
    rules = Rules(radius=0.5, time_limit=0.02, wins_to_take_match=1, max_rounds=2).to_dict()
    rules.update(runner_platform=platform_id(), engine_version="sumo-1")
    result = run(
        {
            "kind": "match",
            "spec": {
                "rules": rules,
                "a": {"tactic": tactic},
                "b": {"tactic": tactic},
                "seed": 1,
                "realtime": False,
            },
        },
        inputs,
        output,
    )
    assert result["status"] == "complete" and result["simulator_status"] == "draw"
    expected = (
        ["counter", "retreat"] if tactic == "file" else ["idle" if tactic == "hold" else tactic] * 2
    )
    assert [p["strategy"] for p in result["policies"]] == expected
    assert result["winner"] is None
    replay = json.loads((output / "match/round-1.json").read_text())
    assert replay["time"][-1] == pytest.approx(0.02)
    assert len(replay["poses"]) == len(replay["time"])
    assert replay["round"]["winner"] is None
    second = json.loads((output / "match/round-2.json").read_text())
    assert second["round"]["number"] == 2
    assert second["round"]["entrants_by_side"] == [1, 0]


def test_wrong_platform_is_refused_before_fighting(tmp_path):
    with pytest.raises(ValueError, match="Event requires"):
        run(
            {"kind": "evaluation", "spec": {"rules": {"runner_platform": "Wrong/Platform"}}},
            tmp_path,
            tmp_path,
        )


def test_sandbox_has_no_network_credentials_or_writable_inputs(tmp_path):
    command = sandbox_command(
        tmp_path / "task.json",
        tmp_path / "inputs",
        tmp_path / "output",
        "image@sha256:pin",
        "test-container",
    )
    assert command[command.index("--network") + 1] == "none"
    assert command[command.index("--memory") + 1] == "1g"
    assert "--read-only" in command and "--cap-drop" in command
    assert any("dst=/inputs,readonly" in arg for arg in command)
    assert "--env" not in command and "--privileged" not in command


@pytest.mark.parametrize("host_uid,host_gid", [(0, 0), (501, 20)])
def test_sandbox_stays_unprivileged_and_can_write_output_for_root_controller(
    tmp_path, monkeypatch, host_uid, host_gid
):
    monkeypatch.setattr("duckfight.portal_worker.os.getuid", lambda: host_uid)
    monkeypatch.setattr("duckfight.portal_worker.os.getgid", lambda: host_gid)
    inputs, output = tmp_path / "inputs", tmp_path / "output"
    inputs.mkdir()
    output.mkdir()
    (inputs / "a.onnx").write_bytes(b"model")
    spec = inputs / "task.json"
    spec.write_text("{}")
    ownership = {}
    monkeypatch.setattr(
        "duckfight.portal_worker.os.chown",
        lambda path, uid, gid: ownership.update({path: (uid, gid)}),
    )
    prepare_sandbox_permissions(inputs, output)
    command = sandbox_command(spec, inputs, output, "runner", "job")
    uid, gid = map(int, command[command.index("--user") + 1].split(":"))
    assert uid != 0
    if host_uid == 0:
        assert ownership[output] == (uid, gid)
        assert ownership[spec] == ownership[inputs / "a.onnx"] == (uid, gid)
    else:
        assert (uid, gid) == (host_uid, host_gid) and not ownership


def test_download_verifies_each_chunk_and_the_frozen_policy_hash(tmp_path):
    data = b"test policy"
    client = PortalClient("http://127.0.0.1:5173", "test-secret")
    client.request = lambda path, **kw: (
        data
        if kw.get("binary")
        else {
            "size": len(data),
            "parts": 1,
            "sha256": hashlib.sha256(data).hexdigest(),
            "chunks": [{"part": 0, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}],
        }
    )
    job = {"id": "job", "lease_token": "lease"}
    client.download(job, "policy", tmp_path / "good.onnx")
    assert (tmp_path / "good.onnx").read_bytes() == data
    with pytest.raises(ValueError, match="locked fighter"):
        client.download(job, "policy", tmp_path / "wrong.onnx", "0" * 64)


def test_remote_runner_credentials_require_https():
    with pytest.raises(ValueError, match="HTTPS"):
        PortalClient("http://remote.example", "secret")
    with pytest.raises(ValueError, match="without a path"):
        PortalClient("https://remote.example/other", "secret")


def test_binary_artifact_transport_has_octet_stream_content_type():
    captured = {}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_PUT(self):
            captured["type"] = self.headers.get("Content-Type")
            captured["data"] = self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b"{}")

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        client = PortalClient(f"http://127.0.0.1:{server.server_port}", "test-secret")
        data = b"\x1f\x8b\x00\xffbinary replay"
        client.request("artifact", data, method="PUT")
        assert captured == {"type": "application/octet-stream", "data": data}
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_runner_never_follows_redirects_with_credentials():
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            seen.append(self.path)
            self.send_response(302)
            self.send_header("Location", "/credential-sink")
            self.end_headers()

        def do_GET(self):
            seen.append(self.path)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        client = PortalClient(f"http://127.0.0.1:{server.server_port}", "private-runner-secret")
        with pytest.raises(RuntimeError, match="HTTP 302"):
            client.request("claim", {"runner": "test"})
        assert seen == ["/api/club/worker/claim"]
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
