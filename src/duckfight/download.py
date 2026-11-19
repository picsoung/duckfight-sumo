"""Obtain the two official legged baselines at an immutable Hub revision."""

import hashlib
from pathlib import Path
from urllib.request import urlopen

from .match import write_json
from .policy import OnnxPolicy

REPOSITORY = "pollen-robotics/microduck-policies"
REVISION = "236d1835b03ac7b45d962efbf2fe3a6940206112"
FILES = {
    "alpha_walking.onnx": "e36332d383997d51401897734cd3e79cf5038406feddb18b4d57ecfb141daa6c",
    "velstand.onnx": "ce894d30b3343036d499bfac1102bdaa58d59a21c1b58401ecb70fb6a2f63e0a",
}
BUNDLED = Path(__file__).parent / "assets/baselines"


def fetch_baselines(directory: Path):
    directory.mkdir(parents=True, exist_ok=True)
    manifest = {
        "repository": REPOSITORY,
        "revision": REVISION,
        "license": "Apache-2.0",
        "policies": [],
    }
    for name, expected_hash in FILES.items():
        path = directory / name
        if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() != expected_hash:
            raise FileExistsError(f"{path} has different bytes; choose an empty --output directory")
    for name, expected_hash in FILES.items():
        path = directory / name
        url = f"https://huggingface.co/{REPOSITORY}/resolve/{REVISION}/{name}"
        if path.exists():
            content = path.read_bytes()
        elif (BUNDLED / name).is_file():
            content = (BUNDLED / name).read_bytes()
        else:
            with urlopen(url, timeout=30) as response:
                content = response.read(16 * 1024 * 1024 + 1)
        if len(content) > 16 * 1024 * 1024:
            raise ValueError("Baseline exceeds the expected 16 MiB limit")
        if hashlib.sha256(content).hexdigest() != expected_hash:
            raise ValueError(f"SHA-256 verification failed for {name}")
        temporary = path.with_suffix(".download")
        temporary.write_bytes(content)
        try:
            policy = OnnxPolicy(temporary)
        except Exception:
            temporary.unlink(missing_ok=True)
            raise
        temporary.replace(path)
        manifest["policies"].append(
            {
                "file": name,
                "sha256": hashlib.sha256(content).hexdigest(),
                "contract": policy.identity["contract"],
            }
        )
    write_json(directory / "baselines.json", manifest)
    return manifest
