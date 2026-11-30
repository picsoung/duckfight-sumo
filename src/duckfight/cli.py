import argparse
import json
import time
from pathlib import Path

from .config import Rules, robot_directory
from .match import load_replay, play_match
from .policy import STRATEGY_CHOICES, PolicySpec


def main():
    parser = argparse.ArgumentParser(prog="duckfight")
    commands = parser.add_subparsers(dest="command", required=True)
    match = commands.add_parser("match", help="Run an authoritative headless match")
    match.add_argument("--a", default="hold", help="A's ONNX path, or hold")
    match.add_argument("--b", default="hold", help="B's ONNX path, or hold")
    for side in ("a", "b"):
        match.add_argument(f"--{side}-strategy", choices=STRATEGY_CHOICES, default="file")
    match.add_argument("--robot-dir")
    match.add_argument("--radius", type=float, default=1.0)
    match.add_argument("--time-limit", type=float, default=45.0)
    match.add_argument(
        "--settle",
        type=float,
        default=0.0,
        help="Optional neutral stance settling, with entrants disabled",
    )
    match.add_argument("--seed", type=int, default=1)
    match.add_argument("--max-rounds", type=int, default=5)
    match.add_argument("--wins", type=int, default=2)
    match.add_argument("--output", type=Path, required=True)
    match.add_argument(
        "--countdown", type=int, default=3, help="Pre-bout countdown seconds in real-time mode"
    )
    match.add_argument(
        "--realtime", action="store_true", help="Pace physics at 1x and publish live poses"
    )
    replay = commands.add_parser("replay", help="Open a saved round in the native MuJoCo viewer")
    replay.add_argument("file", type=Path)
    serve = commands.add_parser("serve", help="Open the local match and replay console")
    serve.add_argument("--robot-dir")
    serve.add_argument("--policies-dir", type=Path, default=Path("policies"))
    serve.add_argument("--store", type=Path, default=Path("runs"))
    serve.add_argument("--port", type=int, default=8000)
    fetch = commands.add_parser("fetch-baselines", help="Download pinned official walking policies")
    fetch.add_argument("--output", type=Path, default=Path("policies"))
    validate = commands.add_parser("validate", help="Check an ONNX policy and run test inference")
    validate.add_argument("file", type=Path)
    validate.add_argument("--team", action="store_true", help="Require a self-directed match entry")
    evaluate = commands.add_parser("evaluate", help="Compare policies over seeds and both sides")
    for side in ("a", "b"):
        evaluate.add_argument(f"--{side}", default="hold")
        evaluate.add_argument(f"--{side}-strategy", choices=STRATEGY_CHOICES, default="pressure")
    evaluate.add_argument("--robot-dir")
    evaluate.add_argument("--radius", type=float, default=0.5)
    evaluate.add_argument("--time-limit", type=float, default=30)
    evaluate.add_argument("--seeds", type=int, nargs="+", default=[1, 2, 3, 4, 5])
    evaluate.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "match":
            result = play_match(
                robot_directory(args.robot_dir),
                (PolicySpec(args.a, args.a_strategy), PolicySpec(args.b, args.b_strategy)),
                Rules(
                    radius=args.radius,
                    time_limit=args.time_limit,
                    settle=args.settle,
                    max_rounds=args.max_rounds,
                    wins_to_take_match=args.wins,
                ),
                args.seed,
                args.output.resolve(),
                realtime=args.realtime,
                countdown_seconds=args.countdown,
            )
            print(
                json.dumps(
                    {k: result[k] for k in ("status", "winner", "score", "rounds")}, indent=2
                )
            )
            print(f"Saved match: {args.output.resolve()}")
        elif args.command == "validate":
            from .validation import validate_policy

            print(json.dumps(validate_policy(args.file.resolve(), team=args.team), indent=2))
        elif args.command == "serve":
            import uvicorn

            from .web import create_app

            uvicorn.run(
                create_app(robot_directory(args.robot_dir), args.policies_dir, args.store),
                host="127.0.0.1",
                port=args.port,
            )
        elif args.command == "fetch-baselines":
            from .download import fetch_baselines

            print(json.dumps(fetch_baselines(args.output.resolve()), indent=2))
        elif args.command == "evaluate":
            from .evaluation import evaluate
            from .match import write_json

            if args.output.exists():
                raise FileExistsError("Evaluation output already exists; choose a new path")
            report = evaluate(
                robot_directory(args.robot_dir),
                (PolicySpec(args.a, args.a_strategy), PolicySpec(args.b, args.b_strategy)),
                Rules(radius=args.radius, time_limit=args.time_limit),
                args.seeds,
            )
            args.output.parent.mkdir(parents=True, exist_ok=True)
            write_json(args.output, report)
            print(
                json.dumps(
                    {
                        key: report[key]
                        for key in ("wins", "draws", "voids", "win_rates", "contact_bouts")
                    },
                    indent=2,
                )
            )
            print(f"Saved evaluation: {args.output.resolve()}")
        else:
            import mujoco
            import mujoco.viewer

            model, replay = load_replay(args.file.resolve())
            data = mujoco.MjData(model)
            with mujoco.viewer.launch_passive(model, data) as viewer:
                viewer.cam.distance = 3.0
                viewer.cam.elevation = -35
                start = time.monotonic()
                while viewer.is_running():
                    elapsed = (time.monotonic() - start) % (float(replay["time"][-1]) + 1)
                    frame = max(0, int(replay["time"].searchsorted(elapsed, side="right")) - 1)
                    with viewer.lock():
                        data.qpos[:] = replay["qpos"][frame]
                        mujoco.mj_forward(model, data)
                    viewer.sync()
                    time.sleep(0.01)
    except (ValueError, OSError) as error:
        parser.exit(2, f"duckfight: {error}\n")


if __name__ == "__main__":
    main()
