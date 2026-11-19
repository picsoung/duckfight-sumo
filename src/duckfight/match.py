"""Bounded first-to-two matches, side swaps, and self-contained replay artifacts."""

import hashlib
import json
import platform
import time
from dataclasses import asdict, replace
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path

import mujoco
import numpy as np

from . import ENGINE_VERSION, __version__
from .config import Rules
from .engine import Duel
from .policy import PolicySpec, load_policy
from .scene import build_arena, web_scene


def write_json(path: Path, content):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(content, allow_nan=False, separators=(",", ":")) + "\n")
    temporary.replace(path)


def round_seed(seed: int, index: int) -> int:
    return int.from_bytes(hashlib.sha256(f"duckfight:{seed}:{index}".encode()).digest()[:4], "big")


def play_match(
    directory: Path,
    specs: tuple[PolicySpec, PolicySpec],
    rules: Rules,
    seed: int,
    output: Path,
    *,
    realtime: bool = False,
    countdown_seconds: int = 3,
) -> dict:
    if not 0 <= countdown_seconds <= 10:
        raise ValueError("countdown_seconds must be between 0 and 10")
    # Never overwrite or mix a previous match's trajectories with a new result.
    output.mkdir(parents=True, exist_ok=False)
    write_json(output / "status.json", {"status": "running", "round": 1})
    summary = None
    live = {"sequence": 0, "kind": "preparing", "status": "running"}

    def publish(kind, **fields):
        if realtime:
            live.update(fields)
            live["sequence"] += 1
            live["kind"] = kind
            write_json(output / "live.json", live)

    publish("preparing")
    try:
        frozen = []
        for index, spec in enumerate(specs):
            if spec.source == "hold":
                frozen.append(spec)
                continue
            snapshot = output / "policies" / f"{'ab'[index]}.onnx"
            snapshot.parent.mkdir(exist_ok=True)
            snapshot.write_bytes(Path(spec.source).read_bytes())
            frozen.append(replace(spec, source=str(snapshot)))
        policies = [load_policy(spec) for spec in frozen]
        for index, original in enumerate(specs):
            if original.source != "hold":
                policies[index].identity.update(
                    {
                        "name": Path(original.source).stem,
                        "source": Path(original.source).name,
                        "snapshot": f"policies/{'ab'[index]}.onnx",
                    }
                )
        arena = build_arena(directory, rules)
        mujoco.mj_saveModel(arena.model, str(output / "scene.mjb"), None)
        write_json(output / "scene.json", web_scene(arena.model))
        summary = {
            "schema_version": 1,
            "engine": ENGINE_VERSION,
            "version": __version__,
            "created_at": datetime.now(UTC).isoformat(),
            "seed": seed,
            "realtime": realtime,
            "mode": "single" if rules.max_rounds == 1 else "best_of_three",
            "countdown_seconds": countdown_seconds if realtime else 0,
            "rules": asdict(rules),
            "model_sha256": arena.fingerprint,
            "implementation_sha256": hashlib.sha256(
                b"".join(
                    (Path(__file__).parent / name).read_bytes()
                    for name in (
                        "config.py",
                        "scene.py",
                        "engine.py",
                        "referee.py",
                        "policy.py",
                        "match.py",
                        "vendor/actuator.py",
                    )
                )
            ).hexdigest(),
            "scene_sha256": hashlib.sha256((output / "scene.mjb").read_bytes()).hexdigest(),
            "runtime": {
                "python": platform.python_version(),
                "system": platform.system(),
                "machine": platform.machine(),
                **{name: version(name) for name in ("mujoco", "onnxruntime", "numpy")},
            },
            "policies": [p.identity for p in policies],
            "rounds": [],
            "score": [0, 0],
            "winner": None,
            "status": "running",
        }
        write_json(output / "match.json", summary)
        publish(
            "ready",
            model_sha256=arena.fingerprint,
            policies=[
                {key: policy[key] for key in ("name", "contract", "strategy")}
                for policy in summary["policies"]
            ],
            radius=rules.radius,
            time_limit=rules.time_limit,
            score=[0, 0],
            mode=summary["mode"],
        )
        for index in range(rules.max_rounds):
            sides = (0, 1) if index % 2 == 0 else (1, 0)
            write_json(output / "status.json", {"status": "running", "round": index + 1})
            # Recreate ONNX sessions each round so no hidden runtime state crosses resets.
            contestants = [load_policy(frozen[i]) for i in sides]
            game = Duel(
                arena,
                contestants,
                [specs[i].strategy for i in sides],
                rules,
                round_seed(seed, index),
            )
            # Freeze the start pose: no policy or physics steps run before the bell.
            for remaining in range(countdown_seconds if realtime else 0, 0, -1):
                publish(
                    "countdown",
                    round=index + 1,
                    entrants_by_side=list(sides),
                    elapsed=0,
                    poses=game.pose().tolist(),
                    winner=None,
                    reason=None,
                    countdown=remaining,
                )
                time.sleep(1.0)
            publish(
                "round_start",
                round=index + 1,
                entrants_by_side=list(sides),
                elapsed=0,
                poses=game.pose().tolist(),
                winner=None,
                reason=None,
                countdown=0,
            )

            def live_frame(elapsed, poses, factor, game=game):
                publish(
                    "frame",
                    elapsed=elapsed,
                    poses=poses.tolist(),
                    realtime_factor=factor,
                    metrics=game.metrics.copy(),
                )

            result = game.run(realtime=True, on_frame=live_frame) if realtime else game.run()
            winner = None if result.verdict.winner is None else sides[result.verdict.winner]
            filename = f"round-{index + 1}.npz"
            np.savez_compressed(
                output / filename,
                time=result.time,
                qpos=result.qpos,
                poses=result.poses,
                actions=result.actions,
            )
            summary["rounds"].append(
                {
                    "number": index + 1,
                    "seed": round_seed(seed, index),
                    "entrants_by_side": sides,
                    "winner": winner,
                    "reason": result.verdict.reason,
                    "elapsed": result.elapsed,
                    "detail": result.detail,
                    "replay": filename,
                    "metrics": result.metrics,
                }
            )
            if winner is not None:
                summary["score"][winner] += 1
            write_json(output / "match.json", summary)
            publish(
                "round_end",
                score=summary["score"].copy(),
                winner=winner,
                reason=result.verdict.reason,
                elapsed=result.elapsed,
                poses=result.poses[-1].tolist(),
            )
            if result.verdict.reason == "simulation_fault":
                summary["status"] = "void"
                break
            if max(summary["score"]) >= rules.wins_to_take_match:
                summary["winner"] = summary["score"].index(max(summary["score"]))
                summary["status"] = "finished"
                break
            if realtime and index + 1 < rules.max_rounds:
                time.sleep(1.0)  # Let spectators read the verdict before the next reset.
        if summary["status"] == "running":
            summary["status"] = "draw"
        write_json(output / "match.json", summary)
        publish(
            "match_end",
            status=summary["status"],
            winner=summary["winner"],
            score=summary["score"].copy(),
        )
        write_json(
            output / "status.json",
            {
                "status": summary["status"],
                "round": len(summary["rounds"]),
            },
        )
        return summary
    except BaseException as error:
        if summary is not None:
            summary["status"], summary["winner"] = "failed", None
            write_json(output / "match.json", summary)
        publish("error", status="failed", error=str(error))
        write_json(output / "status.json", {"status": "failed", "error": str(error)})
        raise


def load_replay(path: Path):
    summary = json.loads((path.parent / "match.json").read_text())
    if summary["runtime"]["mujoco"] != mujoco.__version__:
        raise ValueError("Replay requires the recorded MuJoCo version")
    scene = path.parent / "scene.mjb"
    if hashlib.sha256(scene.read_bytes()).hexdigest() != summary["scene_sha256"]:
        raise ValueError("Replay scene hash mismatch")
    model = mujoco.MjModel.from_binary_path(str(scene))
    with np.load(path, allow_pickle=False) as arrays:
        replay = {key: arrays[key].copy() for key in arrays.files}
    return model, replay
