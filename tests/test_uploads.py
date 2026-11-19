import hashlib

import numpy as np
import pytest
from fastapi.testclient import TestClient
from test_policy import make_policy

from duckfight.web import create_app


@pytest.fixture
def upload_client(robot_dir, tmp_path):
    directory = tmp_path / "policies"
    with TestClient(create_app(robot_dir, directory, tmp_path / "runs")) as client:
        yield client, directory


def send(client, name, content, **kwargs):
    return client.post("/api/policies", params={"filename": name}, content=content, **kwargs)


def test_uploaded_policy_is_immediately_available(upload_client, tmp_path):
    client, directory = upload_client
    source = make_policy(tmp_path / "my-duck.onnx").read_bytes()
    response = send(client, "my duck.onnx", source)
    assert response.status_code == 201
    result = response.json()
    assert result["id"] == "my-duck.onnx"
    assert result["sha256"] == hashlib.sha256(source).hexdigest()
    assert (directory / result["id"]).read_bytes() == source
    assert any(p["id"] == result["id"] for p in client.get("/api/policies").json())
    assert not list(directory.glob(".upload-*"))


def test_uploaded_autonomous_policy_exposes_its_contract(upload_client, tmp_path):
    client, _directory = upload_client
    source = make_policy(
        tmp_path / "autonomous.onnx",
        width=72,
        metadata={"duckfight_contract": "sumo_v1"},
    ).read_bytes()
    assert send(client, "autonomous.onnx", source).status_code == 201
    policy = next(p for p in client.get("/api/policies").json() if p["id"] == "autonomous.onnx")
    assert policy["contract"] == "sumo_v1"


@pytest.mark.parametrize("name", ["../duck.onnx", r"..\duck.onnx", "duck.pt", ""])
def test_upload_cannot_name_an_arbitrary_path(upload_client, name):
    client, directory = upload_client
    assert send(client, name, b"invalid").status_code == 400
    assert not directory.exists()


@pytest.mark.parametrize("content", [b"", b"not an onnx model"])
def test_malformed_upload_is_rejected_and_cleaned_up(upload_client, content):
    client, directory = upload_client
    assert send(client, "invalid.onnx", content).status_code == 400
    assert not list(directory.iterdir())


def test_wrong_observation_contract_is_rejected(upload_client, tmp_path):
    client, directory = upload_client
    source = make_policy(tmp_path / "wrong.onnx", width=51).read_bytes()
    response = send(client, "wrong.onnx", source)
    assert response.status_code == 400
    assert "Expected [1,61]" in response.json()["detail"]
    assert not list(directory.iterdir())


def test_size_limit_checks_the_stream_not_only_its_header(upload_client, monkeypatch):
    client, directory = upload_client
    monkeypatch.setattr("duckfight.uploads.MAX_UPLOAD_BYTES", 8)
    response = send(client, "big.onnx", b"0123456789", headers={"content-length": "1"})
    assert response.status_code == 413
    assert not list(directory.iterdir())


def test_new_upload_never_replaces_an_existing_policy(upload_client, tmp_path):
    client, directory = upload_client
    first = make_policy(tmp_path / "first.onnx").read_bytes()
    second = make_policy(
        tmp_path / "second.onnx", values=np.ones((1, 14), dtype=np.float32)
    ).read_bytes()
    a = send(client, "fighter.onnx", first).json()
    again = send(client, "fighter.onnx", first).json()
    b = send(client, "fighter.onnx", second).json()
    assert again["id"] == a["id"]
    assert b["id"] != a["id"]
    assert (directory / a["id"]).read_bytes() == first
    assert (directory / b["id"]).read_bytes() == second
