"""CPU policy search: fit five tactical parameters while keeping the walker frozen.

This is cross-entropy parameter search, not PPO or neural-network fine-tuning.
Every candidate is evaluated as the exact self-contained ONNX the referee runs.
"""

import argparse
import hashlib
import json
import math
import shutil
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from pathlib import Path

import numpy as np
import onnx

from duckfight.config import Rules, robot_directory
from duckfight.evaluation import evaluate
from duckfight.policy import PolicySpec
from duckfight.validation import validate_policy
from examples.make_fighter import compose

NAMES = ("speed", "turn_gain", "turn_limit", "edge_margin", "alignment_floor")
LOW = np.array([0.2, 0.5, 0.4, 0.04, 0.0])
HIGH = np.array([0.6, 4.0, 2.0, 0.22, 1.0])
START = np.array([0.45, 2.0, 0.8, 0.12, 0.0])
ASSETS = Path(__file__).resolve().parents[1] / "src/duckfight/assets/baselines"


def parameters(values):
    return {name: float(value) for name, value in zip(NAMES, values, strict=True)}


def fitness(report):
    bouts = report["bouts"]
    if not bouts or report["voids"] or any(b["reason"] == "policy_fault" for b in bouts):
        return (-1.0, 0.0)
    # Draws are worth half a training point. Contact only breaks equal fitness;
    # it does not change the referee or award a win in a match.
    return (
        (report["wins"][0] + 0.5 * report["draws"]) / len(bouts),
        report["contact_bouts"] / len(bouts),
    )


def score(job):
    path, opponent, strategy, rules, seeds = job
    started = time.monotonic()
    report = evaluate(
        robot_directory(), (PolicySpec(path), PolicySpec(opponent, strategy)), Rules(**rules), seeds
    )
    report["wall_seconds"] = time.monotonic() - started
    return report


def train(args):
    if args.generations < 1 or args.population < 4 or not 1 <= args.workers <= 16:
        raise ValueError("Use at least one generation, population >= 4 and 1–16 workers")
    if not 0 <= args.seed < 2**32:
        raise ValueError("Optimizer seed must be between 0 and 4294967295")
    for values in (args.train_seeds, args.test_seeds):
        if not values or len(values) != len(set(values)) or any(not 0 <= s < 2**32 for s in values):
            raise ValueError("Use nonempty, distinct seed lists between 0 and 4294967295")
    if set(args.train_seeds) & set(args.test_seeds):
        raise ValueError("Training and held-out test seeds must be disjoint")
    rules = Rules(
        radius=args.radius, time_limit=args.time_limit, max_rounds=1, wins_to_take_match=1
    )
    args.walker = args.walker.resolve()
    hold_opponent = args.opponent == Path("hold")
    if not hold_opponent:
        args.opponent = args.opponent.resolve()
    if not args.walker.is_file() or (not hold_opponent and not args.opponent.is_file()):
        raise ValueError("Walker and opponent ONNX files must exist")
    validate_policy(args.walker)
    if not hold_opponent:
        validate_policy(args.opponent)
    args.output.mkdir(parents=True, exist_ok=False)
    candidates = args.output / "candidates"
    candidates.mkdir()
    started = time.monotonic()
    rng = np.random.default_rng(args.seed)
    mean, std = START.copy(), (HIGH - LOW) * 0.3
    cache, history = {}, []
    best = None
    summary = {
        "method": "cross_entropy_tactical_parameter_search",
        "learned": "five commander parameters; walker weights are frozen",
        "rules": asdict(rules),
        "optimizer_seed": args.seed,
        "train_seeds": args.train_seeds,
        "held_out_test_seeds": args.test_seeds,
        "population": args.population,
        "generations": args.generations,
        "workers": args.workers,
        "walker_sha256": hashlib.sha256(args.walker.read_bytes()).hexdigest(),
        "composer_source_sha256": hashlib.sha256(
            (Path(__file__).parent / "make_fighter.py").read_bytes()
        ).hexdigest(),
        "trainer_source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "opponent_sha256": "builtin:hold"
        if hold_opponent
        else hashlib.sha256(args.opponent.read_bytes()).hexdigest(),
        "opponent_strategy": args.opponent_strategy,
        "history": history,
    }

    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for generation in range(args.generations):
            population = np.clip(rng.normal(mean, std, (args.population, len(NAMES))), LOW, HIGH)
            population[0] = mean if best is None else best["values"]
            records, pending = [], []
            for index, values in enumerate(population):
                key = tuple(float(x) for x in values)
                if key in cache:
                    records.append(cache[key])
                    continue
                path = candidates / f"g{generation:02d}-{index:02d}.onnx"
                compose(args.walker, path, **parameters(values))
                model = onnx.load(path)
                metadata = {p.key: p.value for p in model.metadata_props}
                metadata.update(commander="cpu_parameter_search", training_method=summary["method"])
                onnx.helper.set_model_props(model, metadata)
                onnx.save(model, path)
                job = (
                    str(path.resolve()),
                    str(args.opponent),
                    args.opponent_strategy,
                    asdict(rules),
                    args.train_seeds,
                )
                pending.append((key, values, path, pool.submit(score, job)))
            for key, values, path, future in pending:
                report = future.result()
                record = {
                    "values": values.tolist(),
                    "parameters": parameters(values),
                    "policy": str(path),
                    "fitness": list(fitness(report)),
                    "training": report,
                }
                cache[key] = record
                records.append(record)
                history.append({"generation": generation, **record})
                if generation == 0 and path.name == "g00-00.onnx":
                    shutil.copyfile(path, args.output / "initial.onnx")
                    summary["initial_training"] = report
            records.sort(key=lambda x: tuple(x["fitness"]), reverse=True)
            if best is None or tuple(records[0]["fitness"]) > tuple(best["fitness"]):
                best = records[0]
                shutil.copyfile(best["policy"], args.output / "best.onnx")
            elites = records[: max(2, math.ceil(args.population * 0.25))]
            elite_values = np.array([record["values"] for record in elites])
            mean = elite_values.mean(axis=0)
            std = np.maximum(elite_values.std(axis=0), (HIGH - LOW) * 0.05)
            summary.update(
                best_parameters=best["parameters"],
                best_training=best["training"],
                wall_seconds=time.monotonic() - started,
            )
            (args.output / "parameters.json").write_text(json.dumps(best["parameters"], indent=2))
            (args.output / "training.json").write_text(json.dumps(summary, indent=2))
            print(
                json.dumps(
                    {
                        "generation": generation + 1,
                        "best_fitness": best["fitness"],
                        "wall_seconds": round(summary["wall_seconds"], 1),
                    }
                ),
                flush=True,
            )

    # Test only after selection; held-out scores never choose the checkpoint.
    for label in ("initial", "best"):
        summary[f"{label}_held_out"] = score(
            (
                str((args.output / f"{label}.onnx").resolve()),
                str(args.opponent),
                args.opponent_strategy,
                asdict(rules),
                args.test_seeds,
            )
        )
    summary["validation"] = validate_policy(args.output / "best.onnx")
    summary["wall_seconds"] = time.monotonic() - started
    (args.output / "training.json").write_text(json.dumps(summary, indent=2))
    print(
        json.dumps(
            {
                "best_policy": str(args.output / "best.onnx"),
                "initial_held_out_wins": summary["initial_held_out"]["wins"],
                "best_held_out_wins": summary["best_held_out"]["wins"],
                "best_held_out_draws": summary["best_held_out"]["draws"],
                "wall_seconds": round(summary["wall_seconds"], 1),
            }
        ),
        flush=True,
    )
    return summary


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--walker", type=Path, default=ASSETS / "alpha_walking.onnx")
    p.add_argument("--opponent", type=Path, default=ASSETS / "velstand.onnx")
    p.add_argument("--opponent-strategy", default="counter")
    p.add_argument("--radius", type=float, default=0.5)
    p.add_argument("--time-limit", type=float, default=30)
    p.add_argument("--generations", type=int, default=3)
    p.add_argument("--population", type=int, default=8)
    p.add_argument("--workers", type=int, default=2)
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--train-seeds", nargs="+", type=int, default=[1, 2])
    p.add_argument("--test-seeds", nargs="+", type=int, default=[101, 102, 103, 104, 105])
    p.add_argument("--output", type=Path, required=True)
    return p


if __name__ == "__main__":
    train(parser().parse_args())
