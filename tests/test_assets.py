import hashlib
import json
from pathlib import Path

from duckfight.config import robot_directory


def test_bundled_assets_match_pinned_manifest():
    assets = Path(__file__).parents[1] / "src/duckfight/assets"
    manifest = json.loads((assets / "manifest.json").read_text())
    for name, expected in manifest["files"].items():
        assert hashlib.sha256((assets / name).read_bytes()).hexdigest() == expected, name
    assert robot_directory() == assets / "robot"
