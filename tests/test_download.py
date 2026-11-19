import io

import pytest

from duckfight.download import fetch_baselines


def test_bad_download_never_becomes_a_policy_file(tmp_path, monkeypatch):
    monkeypatch.setattr("duckfight.download.BUNDLED", tmp_path / "absent")
    monkeypatch.setattr("duckfight.download.urlopen", lambda *a, **kw: io.BytesIO(b"bad bytes"))
    with pytest.raises(ValueError, match="SHA-256"):
        fetch_baselines(tmp_path)
    assert not list(tmp_path.iterdir())


def test_download_never_overwrites_different_local_policy(tmp_path):
    path = tmp_path / "alpha_walking.onnx"
    path.write_bytes(b"my policy")
    with pytest.raises(FileExistsError):
        fetch_baselines(tmp_path)
    assert path.read_bytes() == b"my policy"


def test_bundled_baselines_need_no_network(tmp_path, monkeypatch):
    def no_network(*args, **kwargs):
        raise AssertionError("Bundled examples must work offline")
    monkeypatch.setattr("duckfight.download.urlopen", no_network)
    result = fetch_baselines(tmp_path)
    assert len(result["policies"]) == 2
    assert (tmp_path / "alpha_walking.onnx").is_file()
