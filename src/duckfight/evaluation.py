"""Evaluate frozen policy/tactic pairs on both sides of the same seed set."""

import hashlib
import platform
from dataclasses import replace
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

from . import ENGINE_VERSION
from .config import Rules
from .engine import Duel
from .match import round_seed
from .policy import PolicySpec, load_policy
from .scene import build_arena


def evaluate(
    directory: Path,
    specs: tuple[PolicySpec, PolicySpec],
    rules: Rules,
    seeds: list[int],
) -> dict:
    if not seeds or len(set(seeds)) != len(seeds) or any(not 0 <= s < 2**32 for s in seeds):
        raise ValueError("Provide distinct seeds between 0 and 4294967295")
    rules = replace(rules, max_rounds=1, wins_to_take_match=1)
    arena = build_arena(directory, rules)
    report = {
        "engine": ENGINE_VERSION,
        "rules": rules.to_dict(),
        "model_sha256": arena.fingerprint,
        "seeds": seeds,
        "policies": [],
        "bouts": [],
        "wins": [0, 0],
        "draws": 0,
        "voids": 0,
        "runtime": {
            "python": platform.python_version(),
            "system": platform.system(),
            "machine": platform.machine(),
            **{name: version(name) for name in ("mujoco", "onnxruntime", "numpy")},
        },
    }
    with TemporaryDirectory(prefix="duckfight-evaluate-") as temporary:
        frozen = []
        for i, spec in enumerate(specs):
            if spec.source == "hold":
                frozen.append(spec)
            else:
                snapshot = Path(temporary) / f"{i}.onnx"
                snapshot.write_bytes(Path(spec.source).read_bytes())
                frozen.append(replace(spec, source=str(snapshot)))
            identity = load_policy(frozen[-1]).identity.copy()
            if spec.source != "hold":
                identity.update(name=Path(spec.source).stem, source=Path(spec.source).name)
            report["policies"].append(identity)
        for seed in seeds:
            for sides in ((0, 1), (1, 0)):
                game = Duel(
                    arena,
                    [load_policy(frozen[i]) for i in sides],
                    [specs[i].strategy for i in sides],
                    rules,
                    round_seed(seed, 0),
                )
                result = game.run()
                winner = None if result.verdict.winner is None else sides[result.verdict.winner]
                report["bouts"].append(
                    {
                        "seed": seed,
                        "physics_seed": round_seed(seed, 0),
                        "entrants_by_side": list(sides),
                        "winner": winner,
                        "reason": result.verdict.reason,
                        "elapsed": result.elapsed,
                        "detail": result.detail,
                        "metrics": result.metrics,
                    }
                )
                if result.verdict.reason == "simulation_fault":
                    report["voids"] += 1
                elif winner is None:
                    report["draws"] += 1
                else:
                    report["wins"][winner] += 1
    played = len(report["bouts"]) - report["voids"]
    report["win_rates"] = [wins / played if played else None for wins in report["wins"]]
    report["contact_bouts"] = sum(
        bout["metrics"].get("contact_seconds", 0) > 0 for bout in report["bouts"]
    )
    report["implementation_sha256"] = hashlib.sha256(
        b"".join(
            (Path(__file__).parent / name).read_bytes()
            for name in (
                "engine.py",
                "policy.py",
                "scene.py",
                "referee.py",
                "config.py",
                "vendor/actuator.py",
                "evaluation.py",
            )
        )
    ).hexdigest()
    return report
