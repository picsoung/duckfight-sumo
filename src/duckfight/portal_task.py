"""Isolated portal task. No credentials or network access belong in this process."""

import argparse
import dataclasses
import json
import platform
from pathlib import Path

import numpy as np
import onnx

from . import ENGINE_VERSION
from .config import Rules, robot_directory
from .evaluation import evaluate
from .match import play_match, write_json
from .policy import PolicySpec
from .validation import validate_policy


def platform_id():
    machine = {"aarch64": "arm64", "AMD64": "x86_64"}.get(platform.machine(), platform.machine())
    return f"{platform.system()}/{machine}"


def reject_external_weights(path):
    """Inspect nested protobuf messages before ORT can resolve an external path."""
    model = onnx.load(path, load_external_data=False)

    def inspect(message):
        if isinstance(message, onnx.TensorProto) and (
            message.data_location == onnx.TensorProto.EXTERNAL or message.external_data
        ):
            raise ValueError("Export a self-contained ONNX; external weights are unsupported")
        for field, value in message.ListFields():
            if field.type == field.TYPE_MESSAGE:
                for child in value if field.is_repeated else [value]:
                    inspect(child)

    inspect(model)
    onnx.checker.check_model(model)


def run(spec, inputs, output):
    kind = spec["kind"]
    if kind == "validation":
        try:
            path = inputs / "a.onnx"
            reject_external_weights(path)
            result = validate_policy(path, team=True)
            smoke = evaluate(
                robot_directory(),
                (PolicySpec(str(path)), PolicySpec("hold")),
                Rules(radius=0.5, time_limit=0.2),
                [917],
            )
            if smoke["voids"] or any(b["reason"] == "policy_fault" for b in smoke["bouts"]):
                raise ValueError("Policy failed the short physics smoke test")
            result.update(smoke_test=smoke, runner_platform=platform_id())
            return result
        except Exception as error:  # noqa: BLE001 - native parser failures become policy rejections
            return {"valid": False, "error": str(error)[:2000], "runner_platform": platform_id()}
    config = spec["spec"]
    if config["rules"].get("engine_version", ENGINE_VERSION) != ENGINE_VERSION:
        raise ValueError("Runner engine does not match the competition's pinned engine")
    expected_platform = config["rules"].get("runner_platform", "").replace(" ", "")
    if expected_platform and expected_platform.lower() != platform_id().lower():
        raise ValueError(f"Event requires {expected_platform}; this runner is {platform_id()}")
    rules = Rules(
        **{field.name: config["rules"][field.name] for field in dataclasses.fields(Rules)}
    )
    a = inputs / "a.onnx"
    reject_external_weights(a)
    if kind == "evaluation":
        baseline = Path(__file__).parent / "assets/baselines/velstand.onnx"
        return evaluate(
            robot_directory(),
            (PolicySpec(str(a)), PolicySpec(str(baseline), config["opponent_strategy"])),
            rules,
            config["seeds"],
        )
    if kind != "match":
        raise ValueError("Unknown portal task kind")
    b = inputs / "b.onnx"
    reject_external_weights(b)
    result = play_match(
        robot_directory(),
        tuple(
            PolicySpec(
                str(path),
                "idle" if entrant.get("tactic") == "hold" else entrant.get("tactic", "file"),
                locked_strategy=True,
            )
            for path, entrant in ((a, config["a"]), (b, config["b"]))
        ),
        rules,
        config["seed"],
        output / "match",
        realtime=config.get("realtime", True),
        countdown_seconds=3 if config.get("realtime", True) else 0,
    )
    for file in (output / "match").glob("round-*.npz"):
        with np.load(file, allow_pickle=False) as frames:
            # 50 Hz replay poses, retaining the final referee frame.
            indices = np.unique(
                np.r_[np.arange(0, len(frames["time"]), 4), len(frames["time"]) - 1]
            )
            write_json(
                file.with_suffix(".json"),
                {
                    "round": next(
                        r for r in result["rounds"] if r["number"] == int(file.stem.split("-")[1])
                    ),
                    "time": frames["time"][indices].tolist(),
                    "poses": frames["poses"][indices].tolist(),
                },
            )
    result["simulator_status"] = result["status"]
    result["status"] = "complete" if result["status"] in ("finished", "draw") else "failed"
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("spec", type=Path)
    parser.add_argument("--inputs", type=Path, default=Path("/inputs"))
    parser.add_argument("--output", type=Path, default=Path("/outputs"))
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    try:
        result = run(json.loads(args.spec.read_text()), args.inputs, args.output)
        write_json(args.output / "result.json", {"result": result})
    except Exception as error:
        write_json(args.output / "result.json", {"error": str(error)[:2000]})
        raise


if __name__ == "__main__":
    main()
